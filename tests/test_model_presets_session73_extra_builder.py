"""Session 73 extra tests, checkpoint B (Builder): the Sampler and
Scheduler dropdowns of the Sampling card and the three new snapshot
keys (D34 / D35).

    QT_QPA_PLATFORM=offscreen python -m pytest tests/test_model_presets_session73_extra_builder.py -q
"""
import os
import sys
import unittest
from unittest.mock import MagicMock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from tests.test_model_presets_session73 import SamplingCase
from ui.widgets.no_scroll_combobox import NoScrollComboBox
from workers.comfy_worker import patch_graph_for_generation

SAMPLERS = ["euler", "dpmpp_2m", "heun"]
SCHEDULERS = ["normal", "karras", "simple"]


def _state(samplers=SAMPLERS, schedulers=SCHEDULERS, clip_types=("flux",)):
    return {"status": "ok", "message": "",
            "files": {"diffusion": [], "clip": [], "vae": []},
            "choices": {"clip_type": list(clip_types),
                        "sampler": list(samplers),
                        "scheduler": list(schedulers)}}


class BuilderChoiceCase(SamplingCase):
    def sampler(self):
        return self.builder._choice_value(self.builder.combo_comfy_sampler)

    def scheduler(self):
        return self.builder._choice_value(self.builder.combo_comfy_scheduler)

    def pick(self, combo, value):
        index = combo.findData(value)
        self.assertGreaterEqual(index, 0, f"{value} not offered")
        combo.setCurrentIndex(index)

    def rows(self, combo):
        return [combo.itemData(i) for i in range(combo.count())]

    def lists(self, **kwargs):
        self.builder.set_model_files_state(_state(**kwargs))


class TestDropdowns(BuilderChoiceCase):
    def test_start_on_from_workflow(self):
        for combo in (self.builder.combo_comfy_sampler,
                      self.builder.combo_comfy_scheduler):
            self.assertIsInstance(combo, NoScrollComboBox)
            self.assertEqual(combo.count(), 1)
            self.assertEqual(combo.currentText(), "From workflow")
            self.assertEqual(combo.currentData(), "")

    def test_lists_fill_both_dropdowns(self):
        self.lists()
        self.assertEqual(self.rows(self.builder.combo_comfy_sampler),
                         [""] + SAMPLERS)
        self.assertEqual(self.rows(self.builder.combo_comfy_scheduler),
                         [""] + SCHEDULERS)
        self.assertEqual((self.sampler(), self.scheduler()), ("", ""))

    def test_a_state_without_choices_leaves_the_dropdowns_alone(self):
        self.builder.set_model_files_state({"status": "offline", "files": {}})
        self.assertEqual(self.builder.combo_comfy_sampler.count(), 1)

    def test_the_wheel_never_changes_the_value(self):
        self.lists()
        combo = self.builder.combo_comfy_sampler
        self.pick(combo, "heun")
        event = MagicMock()
        combo.wheelEvent(event)
        event.ignore.assert_called_once()
        self.assertEqual(self.sampler(), "heun")


class TestFillOnModelSwitch(BuilderChoiceCase):
    def test_preset_fills_and_switch_clears(self):
        a = self.add_model("Anima")
        b = self.add_model("Plain")
        self.preset(a, sampler="dpmpp_2m", scheduler="karras")
        self.lists()
        self.active(a)
        self.assertEqual((self.sampler(), self.scheduler()),
                         ("dpmpp_2m", "karras"))
        self.active(b)
        self.assertEqual((self.sampler(), self.scheduler()), ("", ""))

    def test_one_field_only(self):
        a = self.add_model("Anima")
        self.preset(a, sampler="heun")
        self.lists()
        self.active(a)
        self.assertEqual((self.sampler(), self.scheduler()), ("heun", ""))

    def test_default_preset_fills_too(self):
        self.preset(None, scheduler="simple")
        self.lists()
        self.active(None)
        self.assertEqual(self.scheduler(), "simple")

    def test_value_missing_from_the_list_is_kept_and_flagged(self):
        a = self.add_model("Anima")
        self.preset(a, sampler="ghost")
        self.lists()
        self.active(a)
        combo = self.builder.combo_comfy_sampler
        self.assertEqual(self.sampler(), "ghost")
        self.assertEqual(self.rows(combo), [""] + SAMPLERS + ["ghost"])
        self.assertIn("not in ComfyUI's list", combo.toolTip())
        self.assertNotIn("not in ComfyUI's list",
                         self.builder.combo_comfy_scheduler.toolTip())

    def test_without_a_list_a_preset_value_is_not_flagged(self):
        a = self.add_model("Anima")
        self.preset(a, sampler="euler")
        self.active(a)
        combo = self.builder.combo_comfy_sampler
        self.assertEqual(self.sampler(), "euler")
        self.assertNotIn("not in ComfyUI's list", combo.toolTip())

    def test_lists_arriving_later_keep_the_selection_without_duplicates(self):
        a = self.add_model("Anima")
        self.preset(a, sampler="euler", scheduler="karras")
        self.active(a)  # no lists yet: values are extra rows
        self.lists()
        self.assertEqual((self.sampler(), self.scheduler()),
                         ("euler", "karras"))
        self.assertEqual(self.rows(self.builder.combo_comfy_sampler),
                         [""] + SAMPLERS)
        self.assertNotIn("not in ComfyUI's list",
                         self.builder.combo_comfy_sampler.toolTip())

    def test_a_refreshed_list_never_changes_a_manual_choice(self):
        self.active(None)
        self.lists()
        self.pick(self.builder.combo_comfy_sampler, "heun")
        self.lists(samplers=["heun", "euler"])
        self.assertEqual(self.sampler(), "heun")
        self.lists(samplers=["euler"])  # heun vanished from ComfyUI
        self.assertEqual(self.sampler(), "heun")
        self.assertIn("not in ComfyUI's list",
                      self.builder.combo_comfy_sampler.toolTip())

    def test_switch_while_disconnected_is_caught_on_connect(self):
        a = self.add_model("Anima")
        b = self.add_model("Turbo")
        self.preset(b, sampler="euler", scheduler="simple")
        self.lists()
        self.active(a)
        self.activate(b)  # a switch while the rail was hidden
        self.builder.refresh_sampling_for_connection()
        self.assertEqual((self.sampler(), self.scheduler()),
                         ("euler", "simple"))


class TestConnectPath(BuilderChoiceCase):
    def connect(self, state):
        self.builder._on_comfy_check_done(
            True, "", "", True, "", [], {}, state)

    def test_the_state_that_arrives_with_the_connection_fills_the_lists(self):
        a = self.add_model("Anima")
        self.preset(a, sampler="heun", scheduler="karras")
        self.active(a)  # no lists yet: the values are extra rows
        self.connect(_state())
        self.assertEqual(self.rows(self.builder.combo_comfy_sampler),
                         [""] + SAMPLERS)
        self.assertEqual(self.rows(self.builder.combo_comfy_scheduler),
                         [""] + SCHEDULERS)
        self.assertEqual((self.sampler(), self.scheduler()),
                         ("heun", "karras"))

    def test_reconnecting_keeps_a_manual_pick(self):
        self.active(None)
        self.connect(_state())
        self.pick(self.builder.combo_comfy_scheduler, "simple")
        self.connect(_state(schedulers=["simple", "normal"]))
        self.assertEqual(self.scheduler(), "simple")


class TestManualChoiceLifetime(BuilderChoiceCase):
    def setUp(self):
        super().setUp()
        self.a = self.add_model("Anima")
        self.preset(self.a, sampler="euler", scheduler="normal")
        self.lists()
        self.active(self.a)
        self.pick(self.builder.combo_comfy_sampler, "heun")
        self.pick(self.builder.combo_comfy_scheduler, "")

    def test_survives_a_list_change_in_settings(self):
        self.builder.refresh_lora_model()  # add / rename / duplicate
        self.assertEqual((self.sampler(), self.scheduler()), ("heun", ""))

    def test_survives_reconnect(self):
        self.builder.refresh_sampling_for_connection()
        self.assertEqual((self.sampler(), self.scheduler()), ("heun", ""))

    def test_is_replaced_by_the_next_model_switch(self):
        b = self.add_model("Turbo")
        self.preset(b, sampler="dpmpp_2m", scheduler="karras")
        self.active(b)
        self.assertEqual((self.sampler(), self.scheduler()),
                         ("dpmpp_2m", "karras"))


class TestSnapshotChoices(BuilderChoiceCase):
    def test_snapshot_carries_type_from_the_preset_and_pickers(self):
        a = self.add_model("Qwen")
        self.preset(a, clip_type="qwen_image", sampler="euler",
                    scheduler="karras")
        self.lists(clip_types=("qwen_image", "flux"))
        self.active(a)
        self.assertEqual(self.press(), 1)
        snap = self.queued_snapshot()
        self.assertEqual(snap["clip_type"], "qwen_image")
        self.assertEqual(snap["sampler"], "euler")
        self.assertEqual(snap["scheduler"], "karras")

    def test_a_manual_pick_beats_the_preset(self):
        a = self.add_model("Qwen")
        self.preset(a, sampler="euler")
        self.lists()
        self.active(a)
        self.pick(self.builder.combo_comfy_sampler, "heun")
        self.assertEqual(self.press(), 1)
        self.assertEqual(self.queued_snapshot()["sampler"], "heun")

    def test_from_workflow_means_empty_even_when_the_preset_has_one(self):
        a = self.add_model("Qwen")
        self.preset(a, sampler="euler", scheduler="karras")
        self.lists()
        self.active(a)
        self.pick(self.builder.combo_comfy_sampler, "")
        self.pick(self.builder.combo_comfy_scheduler, "")
        self.assertEqual(self.press(), 1)
        snap = self.queued_snapshot()
        self.assertEqual((snap["sampler"], snap["scheduler"]), ("", ""))

    def test_default_only_user_queues_empty_choices(self):
        self.active(None)
        self.assertEqual(self.press(), 1)
        snap = self.queued_snapshot()
        for key in ("clip_type", "sampler", "scheduler"):
            self.assertEqual(snap[key], "")
        self.assertEqual(self.criticals, [])
        self.assertEqual(self.questions, [])

    def test_a_model_switch_after_the_click_does_not_touch_the_queue(self):
        a = self.add_model("Qwen")
        b = self.add_model("Turbo")
        self.preset(a, clip_type="qwen_image", sampler="euler")
        self.preset(b, clip_type="flux", sampler="heun")
        self.lists()
        self.active(a)
        self.assertEqual(self.press(), 1)
        self.active(b)
        snap = self.queued_snapshot()
        self.assertEqual(snap["clip_type"], "qwen_image")
        self.assertEqual(snap["sampler"], "euler")

    def test_a_value_missing_from_the_list_does_not_block_the_run(self):
        a = self.add_model("Qwen")
        self.preset(a, sampler="ghost", clip_type="ghost_type")
        self.lists()
        self.active(a)
        self.assertEqual(self.press(), 1)
        self.assertEqual(self.criticals, [])
        self.assertEqual(self.queued_snapshot()["sampler"], "ghost")

    def test_the_queued_snapshot_patches_a_graph_end_to_end(self):
        a = self.add_model("Qwen")
        self.preset(a, clip_type="qwen_image", sampler="euler",
                    scheduler="karras", steps=8)
        self.lists()
        self.active(a)
        self.assertEqual(self.press(), 1)
        snap = self.queued_snapshot()
        graph = {
            "1": {"class_type": "PromptForgeConnection",
                  "inputs": {"prompt": "", "seed": 0, "width": 1,
                             "height": 1, "negative_prompt": ""}},
            "3": {"class_type": "PromptForgeClipLoader",
                  "inputs": {"clip": "c.safetensors",
                             "type": "stable_diffusion"}},
            "5": {"class_type": "KSampler",
                  "inputs": {"sampler_name": "ddim", "scheduler": "normal"}},
        }
        report = {}
        patch_graph_for_generation(graph, "p", 1, 8, 8, "", [],
                                   model_snapshot=snap, report=report)
        self.assertEqual(graph["3"]["inputs"]["type"], "qwen_image")
        self.assertEqual(graph["5"]["inputs"]["sampler_name"], "euler")
        self.assertEqual(graph["5"]["inputs"]["scheduler"], "karras")
        self.assertEqual(graph["1"]["inputs"]["steps"], 8)
        self.assertEqual(report["notes"], [])


if __name__ == "__main__":
    unittest.main()
