"""Session 73 tests: Builder Sampling card, model snapshot, graph
patching and the queue freeze.

Covers the pure patch function on synthetic graphs (D22/D23/D27), the
D28 missing-file check, D25/D23 hints, and the Builder-side rules:
Steps / CFG filled on a real model switch, cleared when the preset has
none, manual edits surviving every non-switch refresh, and the snapshot
frozen at click time.

Run headless with:
    QT_QPA_PLATFORM=offscreen python -m pytest tests.test_model_presets_session73 -q
"""
import os
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from backend.file_manager import update_lora_profile_fields
from tests.test_builder_lora_models_session67 import ModelCase
from ui.dialogs import themed_message_box
from workers.comfy_worker import (
    CONNECTOR_CFG_OUTPUT_SLOT,
    CONNECTOR_STEPS_OUTPUT_SLOT,
    connector_sampling_links,
    patch_graph_for_generation,
)


def _snapshot(**overrides):
    data = {
        "model_id": "m1",
        "model_name": "Anima",
        "diffusion_model": "",
        "clip": "",
        "vae": "",
        "steps": None,
        "cfg": None,
    }
    data.update(overrides)
    return data


def _graph():
    return {
        "1": {
            "class_type": "PromptForgeConnection",
            "inputs": {
                "prompt": "", "seed": 0, "width": 512, "height": 512,
                "negative_prompt": "", "steps": 30, "cfg": 8.0,
            },
        },
        "2": {
            "class_type": "PromptForgeDiffusionLoader",
            "inputs": {"diffusion_model": "old.safetensors",
                       "weight_dtype": "default"},
        },
        "3": {
            "class_type": "PromptForgeClipLoader",
            "inputs": {"clip": "old_clip.safetensors", "type": "stable_diffusion"},
        },
        "4": {
            "class_type": "PromptForgeVaeLoader",
            "inputs": {"vae": "old_vae.safetensors"},
        },
        "5": {
            "class_type": "KSampler",
            "inputs": {"steps": 30, "cfg": 8.0,
                       "sampler_name": "euler", "scheduler": "normal"},
        },
    }


def _patch(graph, snapshot=None, report=None):
    return patch_graph_for_generation(
        graph, "a prompt", 123, 640, 480, "bad stuff", [],
        model_snapshot=snapshot, report=report)


class TestPatchGraph(unittest.TestCase):
    def test_without_snapshot_loaders_are_untouched(self):
        graph = _graph()
        _patch(graph)
        self.assertEqual(
            graph["2"]["inputs"]["diffusion_model"], "old.safetensors")
        self.assertEqual(graph["3"]["inputs"]["clip"], "old_clip.safetensors")
        self.assertEqual(graph["4"]["inputs"]["vae"], "old_vae.safetensors")
        # Connector's own preset widgets stay as they were, too.
        self.assertEqual(graph["1"]["inputs"]["steps"], 30)
        self.assertEqual(graph["1"]["inputs"]["cfg"], 8.0)

    def test_files_are_written_into_the_single_loaders(self):
        graph = _graph()
        _patch(graph, _snapshot(
            diffusion_model="Anima\\anima.safetensors",
            clip="t5\\qwen.safetensors",
            vae="vae\\ae.safetensors"))
        self.assertEqual(
            graph["2"]["inputs"]["diffusion_model"],
            "Anima\\anima.safetensors")
        self.assertEqual(graph["3"]["inputs"]["clip"], "t5\\qwen.safetensors")
        self.assertEqual(graph["4"]["inputs"]["vae"], "vae\\ae.safetensors")
        # Non-file widgets stay user-controlled (D24).
        self.assertEqual(graph["2"]["inputs"]["weight_dtype"], "default")
        self.assertEqual(graph["3"]["inputs"]["type"], "stable_diffusion")

    def test_empty_file_fields_are_do_not_touch(self):
        graph = _graph()
        _patch(graph, _snapshot(diffusion_model="", clip="", vae=""))
        self.assertEqual(
            graph["2"]["inputs"]["diffusion_model"], "old.safetensors")
        self.assertEqual(graph["3"]["inputs"]["clip"], "old_clip.safetensors")
        self.assertEqual(graph["4"]["inputs"]["vae"], "old_vae.safetensors")

    def test_steps_and_cfg_go_through_the_connector(self):
        graph = _graph()
        _patch(graph, _snapshot(steps=8, cfg=1.5))
        self.assertEqual(graph["1"]["inputs"]["steps"], 8)
        self.assertEqual(graph["1"]["inputs"]["cfg"], 1.5)
        # S73 does NOT patch the sampler itself (that is S73 extra).
        self.assertEqual(graph["5"]["inputs"]["steps"], 30)
        self.assertEqual(graph["5"]["inputs"]["cfg"], 8.0)

    def test_empty_steps_and_cfg_leave_the_widgets_alone(self):
        graph = _graph()
        _patch(graph, _snapshot(steps=None, cfg=None))
        self.assertEqual(graph["1"]["inputs"]["steps"], 30)
        self.assertEqual(graph["1"]["inputs"]["cfg"], 8.0)

    def test_multi_loader_is_reported_and_not_guessed(self):
        graph = _graph()
        graph["6"] = {
            "class_type": "PromptForgeDiffusionLoader",
            "inputs": {"diffusion_model": "second.safetensors"},
        }
        report = {}
        _patch(graph, _snapshot(
            diffusion_model="new.safetensors",
            clip="new_clip.safetensors", steps=4), report=report)
        self.assertEqual(
            graph["2"]["inputs"]["diffusion_model"], "old.safetensors")
        self.assertEqual(
            graph["6"]["inputs"]["diffusion_model"], "second.safetensors")
        # Other fields are independent: clip and steps still apply.
        self.assertEqual(graph["3"]["inputs"]["clip"], "new_clip.safetensors")
        self.assertEqual(graph["1"]["inputs"]["steps"], 4)
        notes = report.get("notes") or []
        self.assertEqual(len(notes), 1)
        self.assertIn("PromptForgeDiffusionLoader", notes[0])
        self.assertIn("2", notes[0])

    def test_clean_patch_reports_no_notes(self):
        report = {}
        _patch(_graph(), _snapshot(clip="c.safetensors", steps=5), report=report)
        self.assertEqual(report.get("notes"), [])

    def test_garbage_snapshot_is_ignored_not_fatal(self):
        graph = _graph()
        report = {}
        _patch(graph, {"steps": "many", "cfg": object(),
                       "diffusion_model": 5, "clip": None, "vae": False},
               report=report)
        self.assertEqual(
            graph["2"]["inputs"]["diffusion_model"], "old.safetensors")
        self.assertEqual(graph["1"]["inputs"]["steps"], 30)
        self.assertEqual(graph["1"]["inputs"]["cfg"], 8.0)
        self.assertEqual(report.get("notes"), [])


class TestConnectorLinks(unittest.TestCase):
    def _linked_graph(self, steps=True, cfg=True):
        inputs = {"model": ["1", 0]}
        if steps:
            inputs["steps"] = ["1", CONNECTOR_STEPS_OUTPUT_SLOT]
        if cfg:
            inputs["cfg"] = ["1", CONNECTOR_CFG_OUTPUT_SLOT]
        graph = _graph()
        graph["5"]["inputs"] = inputs
        return graph

    def test_both_linked(self):
        self.assertEqual(connector_sampling_links(self._linked_graph()),
                         {"steps": True, "cfg": True})

    def test_missing_cfg(self):
        self.assertEqual(
            connector_sampling_links(self._linked_graph(cfg=False)),
            {"steps": True, "cfg": False})

    def test_missing_both(self):
        self.assertEqual(
            connector_sampling_links(self._linked_graph(False, False)),
            {"steps": False, "cfg": False})

    def test_no_connector_returns_empty(self):
        graph = _graph()
        del graph["1"]
        self.assertEqual(connector_sampling_links(graph), {})


class SamplingCase(ModelCase):
    """ModelCase gives an isolated data dir, a real BuilderTab, the
    Settings-style model helpers and a patched queue starter."""

    def setUp(self):
        super().setUp()
        self.builder._sampling_filled_model = None
        self.builder._model_files_state = None
        self.builder._sampling_links = {}
        self.builder.comfy_workflow_ok = True
        self.builder._refresh_sampling_hint()
        # ModelCase records just the critical text; the D28 dialog's title
        # is part of the requirement too, so record both.
        self.critical_titles = []

        def _critical(*a, **k):
            self.critical_titles.append(a[1] if len(a) > 1 else "")
            self.criticals.append(a[2] if len(a) > 2 else "")

        p = patch.object(themed_message_box, "critical", _critical)
        p.start()
        self.addCleanup(p.stop)

    def preset(self, pid, **fields):
        update_lora_profile_fields(self.data_dir, pid, **fields)

    def active(self, pid):
        self.activate(pid)
        self.builder.refresh_lora_model()

    def fields(self):
        return (self.builder.ent_comfy_steps.text(),
                self.builder.ent_comfy_cfg.text())

    def press(self):
        return self.press_generate()

    def queued_snapshot(self):
        self.assertEqual(len(self.builder._comfy_queue), 1)
        return self.builder._comfy_queue[0]["model_snapshot"]


class TestSamplingFill(SamplingCase):
    def test_default_preset_fills_the_fields(self):
        self.preset(None, steps=20, cfg=7.5)
        self.active(None)
        self.assertEqual(self.fields(), ("20", "7.5"))

    def test_model_switch_fills_and_clears(self):
        a = self.add_model("Anima")
        b = self.add_model("Turbo")
        self.preset(a, steps=8, cfg=1.5)
        self.active(a)
        self.assertEqual(self.fields(), ("8", "1.5"))
        self.active(b)
        self.assertEqual(self.fields(), ("", ""))

    def test_empty_preset_does_not_inherit_the_previous_model(self):
        a = self.add_model("Anima")
        b = self.add_model("Plain")
        self.preset(a, steps=8, cfg=1.5)
        self.active(a)
        self.active(b)
        self.assertEqual(self.fields(), ("", ""))

    def test_manual_edit_survives_a_list_change(self):
        a = self.add_model("Anima")
        self.preset(a, steps=8, cfg=1.5)
        self.active(a)
        self.builder.ent_comfy_steps.setText("42")
        self.builder.ent_comfy_cfg.setText("3,5")
        # add / rename / duplicate all end in this same refresh call.
        self.builder.refresh_lora_model()
        self.assertEqual(self.fields(), ("42", "3,5"))

    def test_manual_edit_survives_reconnect(self):
        a = self.add_model("Anima")
        self.preset(a, steps=8)
        self.active(a)
        self.builder.ent_comfy_steps.setText("12")
        self.builder.refresh_sampling_for_connection()
        self.assertEqual(self.builder.ent_comfy_steps.text(), "12")

    def test_switch_while_disconnected_is_caught_on_connect(self):
        a = self.add_model("Anima")
        b = self.add_model("Turbo")
        self.preset(b, steps=4, cfg=2)
        self.active(a)
        self.activate(b)  # no refresh: simulates a hidden/absent rail
        self.builder.refresh_sampling_for_connection()
        self.assertEqual(self.fields(), ("4", "2"))


class TestSnapshotAndQueue(SamplingCase):
    def test_snapshot_holds_the_preset_and_sampling_values(self):
        a = self.add_model("Anima")
        self.preset(a, diffusion_model="Anima\\a.safetensors",
                    clip="clip\\t5.safetensors", steps=8, cfg=1.5)
        self.active(a)
        self.assertEqual(self.press(), 1)
        snapshot = self.queued_snapshot()
        self.assertEqual(snapshot["model_id"], a)
        self.assertEqual(snapshot["model_name"], "Anima")
        self.assertEqual(snapshot["diffusion_model"], "Anima\\a.safetensors")
        self.assertEqual(snapshot["clip"], "clip\\t5.safetensors")
        self.assertEqual(snapshot["vae"], "")
        self.assertEqual(snapshot["steps"], 8)
        self.assertEqual(snapshot["cfg"], 1.5)

    def test_empty_fields_are_none(self):
        self.active(None)
        self.assertEqual(self.press(), 1)
        snapshot = self.queued_snapshot()
        self.assertIsNone(snapshot["steps"])
        self.assertIsNone(snapshot["cfg"])
        self.assertEqual(snapshot["diffusion_model"], "")

    def test_comma_cfg_is_normalised(self):
        self.active(None)
        self.builder.ent_comfy_cfg.setText("1,5")
        self.assertEqual(self.press(), 1)
        self.assertEqual(self.queued_snapshot()["cfg"], 1.5)

    def test_manual_values_win_over_the_preset(self):
        a = self.add_model("Anima")
        self.preset(a, steps=8, cfg=1.5)
        self.active(a)
        self.builder.ent_comfy_steps.setText("20")
        self.builder.ent_comfy_cfg.setText("")
        self.assertEqual(self.press(), 1)
        snapshot = self.queued_snapshot()
        self.assertEqual(snapshot["steps"], 20)
        self.assertIsNone(snapshot["cfg"])

    def test_model_switch_after_click_does_not_touch_the_queue(self):
        a = self.add_model("Anima")
        b = self.add_model("Turbo")
        self.preset(a, steps=8)
        self.preset(b, steps=2)
        self.active(a)
        self.assertEqual(self.press(), 1)
        self.active(b)
        snapshot = self.queued_snapshot()
        self.assertEqual(snapshot["model_id"], a)
        self.assertEqual(snapshot["steps"], 8)

    def test_invalid_steps_are_not_queued(self):
        self.active(None)
        self.builder.ent_comfy_steps.setText("many")
        self.assertEqual(self.press(), 0)

    def test_zero_and_negative_steps_are_rejected(self):
        self.active(None)
        for value in ("0", "-4"):
            self.builder.ent_comfy_steps.setText(value)
            self.assertEqual(self.press(), 0)

    def test_invalid_cfg_is_not_queued(self):
        self.active(None)
        self.builder.ent_comfy_cfg.setText("high")
        self.assertEqual(self.press(), 0)

    def test_negative_cfg_is_rejected(self):
        self.active(None)
        self.builder.ent_comfy_cfg.setText("-1")
        self.assertEqual(self.press(), 0)


class TestMissingModelFile(SamplingCase):
    def _model_with_file(self):
        pid = self.add_model("Anima")
        self.preset(pid, diffusion_model="Anima\\a.safetensors",
                    clip="clip\\t5.safetensors")
        self.active(pid)
        return pid

    def test_missing_file_blocks_with_a_named_error(self):
        self._model_with_file()
        self.builder._model_files_state = {
            "status": "ok",
            "files": {"diffusion": ["Other\\b.safetensors"],
                      "clip": [], "vae": []},
            "message": "",
        }
        self.assertEqual(self.press(), 0)
        text = "\n".join(self.criticals)
        self.assertIn("Missing model file", self.critical_titles)
        self.assertIn("Anima\\a.safetensors", text)
        self.assertIn("clip\\t5.safetensors", text)

    def test_present_files_pass(self):
        self._model_with_file()
        self.builder._model_files_state = {
            "status": "ok",
            "files": {"diffusion": ["Anima\\a.safetensors"],
                      "clip": ["clip\\t5.safetensors"], "vae": []},
            "message": "",
        }
        self.assertEqual(self.press(), 1)

    def test_check_is_skipped_when_lists_are_not_loaded(self):
        self._model_with_file()
        self.builder._model_files_state = {
            "status": "offline", "files": {}, "message": "offline"}
        self.assertEqual(self.press(), 1)
        self.assertIn("skipping the model file check",
                      self.builder.lbl_comfy_result_status.text())

    def test_old_pack_state_also_skips_the_file_check(self):
        self._model_with_file()
        self.builder._model_files_state = {
            "status": "old_pack", "files": {}, "message": "update"}
        self.assertEqual(self.press(), 1)


class TestHints(SamplingCase):
    def test_old_pack_hint(self):
        self.builder.set_model_files_state({
            "status": "old_pack", "files": {}, "message": "update"})
        self.assertFalse(self.builder.lbl_sampling_hint.isHidden())
        self.assertIn("1.2.0", self.builder.lbl_sampling_hint.text())

    def test_unlinked_steps_hint(self):
        self.builder._sampling_links = {"steps": False, "cfg": True}
        self.builder._refresh_sampling_hint()
        self.assertFalse(self.builder.lbl_sampling_hint.isHidden())
        text = self.builder.lbl_sampling_hint.text()
        self.assertIn("Steps", text)
        self.assertNotIn("CFG", text)

    def test_unlinked_both_hint(self):
        self.builder._sampling_links = {"steps": False, "cfg": False}
        self.builder._refresh_sampling_hint()
        self.assertIn("Steps / CFG", self.builder.lbl_sampling_hint.text())

    def test_linked_outputs_hide_the_hint(self):
        self.builder._sampling_links = {"steps": True, "cfg": True}
        self.builder._refresh_sampling_hint()
        self.assertTrue(self.builder.lbl_sampling_hint.isHidden())

    def test_no_workflow_hides_the_link_hint(self):
        self.builder.comfy_workflow_ok = False
        self.builder._sampling_links = {"steps": False, "cfg": False}
        self.builder._refresh_sampling_hint()
        self.assertTrue(self.builder.lbl_sampling_hint.isHidden())

    def test_model_files_state_is_reused(self):
        self.builder.set_model_files_state({
            "status": "ok",
            "files": {"diffusion": ["a"], "clip": ["b"], "vae": ["c"]},
            "message": "",
        })
        files, loaded = self.builder._available_model_files()
        self.assertTrue(loaded)
        self.assertEqual(files["clip"], ["b"])


class TestNoBehaviourChange(SamplingCase):
    """Acceptance 1: no presets and no PromptForge loader nodes means
    today's behaviour, byte for byte."""

    def test_empty_snapshot_patches_exactly_like_no_snapshot(self):
        import copy
        a, b = _graph(), _graph()
        _patch(a)
        _patch(b, _snapshot())
        self.assertEqual(a, b)

    def test_graph_without_loader_nodes_is_untouched_by_a_full_preset(self):
        graph = {
            "1": {"class_type": "PromptForgeConnection",
                  "inputs": {"prompt": "", "seed": 0, "width": 1,
                             "height": 1, "negative_prompt": ""}},
            "2": {"class_type": "UNETLoader",
                  "inputs": {"unet_name": "stock.safetensors"}},
        }
        report = {}
        _patch(graph, _snapshot(diffusion_model="x.safetensors",
                                clip="c.safetensors", vae="v.safetensors"),
               report=report)
        self.assertEqual(graph["2"]["inputs"],
                         {"unet_name": "stock.safetensors"})
        # Zero loaders is not an error and not a note (D22).
        self.assertEqual(report.get("notes"), [])

    def test_default_only_user_queues_an_all_empty_snapshot(self):
        self.active(None)
        self.assertEqual(self.press(), 1)
        snapshot = self.queued_snapshot()
        for key in ("diffusion_model", "clip", "vae"):
            self.assertEqual(snapshot[key], "")
        self.assertIsNone(snapshot["steps"])
        self.assertIsNone(snapshot["cfg"])
        self.assertEqual(self.criticals, [])
        self.assertEqual(self.questions, [])

    def test_sampling_fields_start_empty_without_presets(self):
        self.active(None)
        self.assertEqual(self.fields(), ("", ""))


if __name__ == "__main__":
    unittest.main()
