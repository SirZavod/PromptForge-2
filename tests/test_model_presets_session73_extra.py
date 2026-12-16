"""Session 73 extra tests, checkpoint A: the text encoder `type`, sampler
and scheduler as per-model fields (D34 / D35 / D36 / D37).

Covers: storage of the three fields (tolerant read, empty = not written,
Default, duplicate), `get_object_info` / `combo_choices`, the `choices`
key of `collect_model_files`, and the graph patch on synthetic graphs
(single / none / several nodes, KSampler + KSamplerAdvanced counted
together, links never overwritten, grouped notes).

    QT_QPA_PLATFORM=offscreen python -m pytest tests/test_model_presets_session73_extra.py -q
"""
import json
import os
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from backend.comfy_client import ComfyUIClient, ComfyUIError, combo_choices
from backend.constants import (
    MODEL_CHOICE_FIELDS,
    MODEL_PRESET_FIELDS,
    MODEL_TEXT_FIELDS,
)
from backend.file_manager import (
    add_lora_profile,
    duplicate_lora_profile,
    get_model_preset,
    lora_profiles_path,
    update_lora_profile_fields,
)
from tests.test_model_presets_session71 import FakeClient
from workers.comfy_worker import (
    collect_model_files,
    collect_node_choices,
    patch_graph_for_generation,
)

# ------------------------------------------------------------- helpers --


def _object_info(class_type, **combos):
    """A /object_info/<class> response with the given combo widgets."""
    required = {name: [list(values), {}] for name, values in combos.items()}
    return {class_type: {"input": {"required": required}}}


KSAMPLER_INFO = _object_info(
    "KSampler", sampler_name=["euler", "dpmpp_2m"],
    scheduler=["normal", "karras"])
CLIP_INFO = _object_info(
    "PromptForgeClipLoader", type=["stable_diffusion", "qwen_image"])


class ChoiceClient(FakeClient):
    """FakeClient that also answers /object_info/<class>."""

    def __init__(self, infos=None, **kwargs):
        super().__init__(**kwargs)
        self.infos = infos if infos is not None else {}
        self.info_calls = []

    def get_object_info(self, class_type):
        self.info_calls.append(class_type)
        if not self.online:
            raise ComfyUIError("offline")
        # Like ComfyUI: {class: definition}, or {} for an unknown class.
        if class_type in self.infos:
            return {class_type: self.infos[class_type]}
        return {}


def _snapshot(**overrides):
    data = {
        "model_id": "m1", "model_name": "Qwen",
        "diffusion_model": "", "clip": "", "vae": "",
        "clip_type": "", "sampler": "", "scheduler": "",
        "steps": None, "cfg": None,
    }
    data.update(overrides)
    return data


def _graph(**extra):
    graph = {
        "1": {"class_type": "PromptForgeConnection",
              "inputs": {"prompt": "", "seed": 0, "width": 512, "height": 512,
                         "negative_prompt": "", "steps": 30, "cfg": 8.0}},
        "3": {"class_type": "PromptForgeClipLoader",
              "inputs": {"clip": "old_clip.safetensors",
                         "type": "stable_diffusion"}},
        "5": {"class_type": "KSampler",
              "inputs": {"steps": 30, "cfg": 8.0,
                         "sampler_name": "euler", "scheduler": "normal"}},
    }
    graph.update(extra)
    return graph


def _patch(graph, snapshot=None, report=None):
    return patch_graph_for_generation(
        graph, "a prompt", 1, 640, 480, "bad", [],
        model_snapshot=snapshot, report=report)


# ------------------------------------------------------------- storage --


class TestFieldStorage(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        self.pid = add_lora_profile(self.dir, "Qwen")["id"]

    def read_json(self):
        with open(lora_profiles_path(self.dir), encoding="utf-8") as fh:
            return json.load(fh)

    def test_field_groups(self):
        self.assertEqual(MODEL_CHOICE_FIELDS, ("clip_type", "sampler", "scheduler"))
        for field in MODEL_CHOICE_FIELDS:
            self.assertIn(field, MODEL_TEXT_FIELDS)
            self.assertIn(field, MODEL_PRESET_FIELDS)

    def test_round_trip_and_strip(self):
        preset = update_lora_profile_fields(
            self.dir, self.pid, clip_type=" qwen_image ",
            sampler="euler", scheduler="karras")
        self.assertEqual(
            (preset["clip_type"], preset["sampler"], preset["scheduler"]),
            ("qwen_image", "euler", "karras"))
        again = get_model_preset(self.dir, self.pid)
        self.assertEqual(again["clip_type"], "qwen_image")
        self.assertEqual(again["sampler"], "euler")
        self.assertEqual(again["scheduler"], "karras")

    def test_garbage_loads_as_empty(self):
        update_lora_profile_fields(
            self.dir, self.pid, clip_type=5, sampler=["x"], scheduler=None)
        preset = get_model_preset(self.dir, self.pid)
        self.assertEqual(
            (preset["clip_type"], preset["sampler"], preset["scheduler"]),
            ("", "", ""))

    def test_hand_edited_file_is_read_tolerantly(self):
        doc = self.read_json()
        doc["profiles"][0].update(
            {"clip_type": 7, "sampler": " dpmpp_2m ", "scheduler": True})
        with open(lora_profiles_path(self.dir), "w", encoding="utf-8") as fh:
            json.dump(doc, fh)
        preset = get_model_preset(self.dir, self.pid)
        self.assertEqual(preset["clip_type"], "")
        self.assertEqual(preset["sampler"], "dpmpp_2m")
        self.assertEqual(preset["scheduler"], "")

    def test_empty_fields_are_not_written(self):
        update_lora_profile_fields(self.dir, self.pid, steps=20)
        record = self.read_json()["profiles"][0]
        for field in MODEL_CHOICE_FIELDS:
            self.assertNotIn(field, record)
        update_lora_profile_fields(self.dir, self.pid, sampler="euler")
        self.assertEqual(self.read_json()["profiles"][0]["sampler"], "euler")
        update_lora_profile_fields(self.dir, self.pid, sampler="")
        self.assertNotIn("sampler", self.read_json()["profiles"][0])

    def test_default_preset_holds_the_fields_too(self):
        preset = update_lora_profile_fields(
            self.dir, None, clip_type="flux", sampler="euler")
        self.assertTrue(preset["is_default"])
        self.assertEqual(preset["clip_type"], "flux")
        self.assertEqual(preset["scheduler"], "")
        self.assertEqual(self.read_json()["default"]["sampler"], "euler")

    def test_duplicate_copies_the_fields(self):
        update_lora_profile_fields(
            self.dir, self.pid, clip_type="qwen_image", scheduler="karras")
        copy_id = duplicate_lora_profile(self.dir, self.pid)["id"]
        copy = get_model_preset(self.dir, copy_id)
        self.assertEqual(copy["clip_type"], "qwen_image")
        self.assertEqual(copy["scheduler"], "karras")

    def test_unrelated_update_keeps_the_fields(self):
        update_lora_profile_fields(self.dir, self.pid, sampler="euler")
        update_lora_profile_fields(self.dir, self.pid, cfg=3.5)
        self.assertEqual(get_model_preset(self.dir, self.pid)["sampler"], "euler")


# ------------------------------------------------- object_info / combos --


class TestComboChoices(unittest.TestCase):
    def test_reads_the_first_item_of_the_widget(self):
        self.assertEqual(
            combo_choices(KSAMPLER_INFO, "KSampler", "sampler_name"),
            ["euler", "dpmpp_2m"])

    def test_dedupes_and_drops_non_strings(self):
        info = _object_info("K", f=["a", "b", "a", "", 3, None])
        self.assertEqual(combo_choices(info, "K", "f"), ["a", "b"])

    def test_unknown_shapes_mean_no_list(self):
        for info in ({}, [], None, "x", {"K": None}, {"K": {}},
                     {"K": {"input": {}}},
                     {"K": {"input": {"required": {"f": ["INT", {}]}}}},
                     {"K": {"input": {"required": {"f": []}}}},
                     {"K": {"input": {"required": {"f": "euler"}}}}):
            self.assertEqual(combo_choices(info, "K", "f"), [], info)

    def test_missing_field(self):
        self.assertEqual(combo_choices(KSAMPLER_INFO, "KSampler", "nope"), [])


class TestGetObjectInfo(unittest.TestCase):
    def test_path_and_result(self):
        client = ComfyUIClient()
        with patch.object(client, "_get", return_value=KSAMPLER_INFO) as get:
            self.assertEqual(client.get_object_info("KSampler"), KSAMPLER_INFO)
        get.assert_called_once_with("/object_info/KSampler")

    def test_class_name_is_quoted(self):
        client = ComfyUIClient()
        with patch.object(client, "_get", return_value={}) as get:
            client.get_object_info("a/b c")
        get.assert_called_once_with("/object_info/a%2Fb%20c")

    def test_unknown_class_is_an_empty_object(self):
        client = ComfyUIClient()
        with patch.object(client, "_get", return_value={}):
            self.assertEqual(client.get_object_info("Nope"), {})

    def test_non_object_raises(self):
        client = ComfyUIClient()
        with patch.object(client, "_get", return_value=["x"]):
            with self.assertRaises(ComfyUIError):
                client.get_object_info("KSampler")


class TestCollectNodeChoices(unittest.TestCase):
    ALL = {**CLIP_INFO, **KSAMPLER_INFO}

    def test_full(self):
        choices = collect_node_choices(ChoiceClient(self.ALL))
        self.assertEqual(choices, {
            "clip_type": ["stable_diffusion", "qwen_image"],
            "sampler": ["euler", "dpmpp_2m"],
            "scheduler": ["normal", "karras"]})

    def test_falls_back_to_ksampler_advanced_per_field(self):
        advanced = _object_info("KSamplerAdvanced", sampler_name=["adv"],
                                scheduler=["advsched"])
        choices = collect_node_choices(ChoiceClient(advanced))
        self.assertEqual(choices["sampler"], ["adv"])
        self.assertEqual(choices["scheduler"], ["advsched"])
        self.assertEqual(choices["clip_type"], [])
        partial = _object_info("KSampler", sampler_name=["euler"])
        mixed = ChoiceClient({**partial, **advanced})
        choices = collect_node_choices(mixed)
        self.assertEqual(choices["sampler"], ["euler"])
        self.assertEqual(choices["scheduler"], ["advsched"])

    def test_old_pack_only_loses_clip_type(self):
        choices = collect_node_choices(ChoiceClient(KSAMPLER_INFO))
        self.assertEqual(choices["clip_type"], [])
        self.assertTrue(choices["sampler"])
        self.assertTrue(choices["scheduler"])

    def test_failures_never_raise(self):
        class Broken:
            def get_object_info(self, class_type):
                raise RuntimeError("boom")
        self.assertEqual(
            collect_node_choices(Broken()),
            {"clip_type": [], "sampler": [], "scheduler": []})
        self.assertEqual(
            collect_node_choices(object()),
            {"clip_type": [], "sampler": [], "scheduler": []})

    def test_stops_asking_once_both_lists_are_known(self):
        client = ChoiceClient(self.ALL)
        collect_node_choices(client)
        self.assertNotIn("KSamplerAdvanced", client.info_calls)


class TestCollectModelFilesChoices(unittest.TestCase):
    ALL = {**CLIP_INFO, **KSAMPLER_INFO}

    def test_ok_carries_choices(self):
        state = collect_model_files(ChoiceClient(self.ALL))
        self.assertEqual(state["status"], "ok")
        self.assertEqual(state["choices"]["sampler"], ["euler", "dpmpp_2m"])

    def test_old_pack_still_carries_sampler_lists(self):
        state = collect_model_files(
            ChoiceClient(KSAMPLER_INFO, new_pack=False))
        self.assertEqual(state["status"], "old_pack")
        self.assertEqual(state["choices"]["clip_type"], [])
        self.assertEqual(state["choices"]["scheduler"], ["normal", "karras"])

    def test_file_listing_error_still_carries_choices(self):
        state = collect_model_files(ChoiceClient(self.ALL, fail=True))
        self.assertEqual(state["status"], "error")
        self.assertEqual(state["choices"]["clip_type"][1], "qwen_image")

    def test_offline_has_the_key_with_empty_lists(self):
        client = ChoiceClient(self.ALL, online=False)
        state = collect_model_files(client)
        self.assertEqual(state["status"], "offline")
        self.assertEqual(
            state["choices"], {"clip_type": [], "sampler": [], "scheduler": []})
        self.assertEqual(client.info_calls, [])


# ----------------------------------------------------------- the patch --


class TestPatchChoices(unittest.TestCase):
    def test_all_three_are_written(self):
        graph = _graph()
        _patch(graph, _snapshot(clip_type="qwen_image", sampler="dpmpp_2m",
                                scheduler="karras"))
        self.assertEqual(graph["3"]["inputs"]["type"], "qwen_image")
        self.assertEqual(graph["5"]["inputs"]["sampler_name"], "dpmpp_2m")
        self.assertEqual(graph["5"]["inputs"]["scheduler"], "karras")
        # The file widget next to `type` is not touched by an empty file.
        self.assertEqual(graph["3"]["inputs"]["clip"], "old_clip.safetensors")

    def test_only_the_set_field_is_written(self):
        graph = _graph()
        _patch(graph, _snapshot(sampler="heun"))
        self.assertEqual(graph["5"]["inputs"]["sampler_name"], "heun")
        self.assertEqual(graph["5"]["inputs"]["scheduler"], "normal")
        self.assertEqual(graph["3"]["inputs"]["type"], "stable_diffusion")

    def test_without_snapshot_nothing_changes(self):
        graph = _graph()
        _patch(graph)
        self.assertEqual(graph["5"]["inputs"],
                         {"steps": 30, "cfg": 8.0,
                          "sampler_name": "euler", "scheduler": "normal"})
        self.assertEqual(graph["3"]["inputs"],
                         {"clip": "old_clip.safetensors",
                          "type": "stable_diffusion"})

    def test_empty_blank_and_bad_values_do_not_touch(self):
        for bad in ("", "   ", None, 5, True, ["euler"], {"a": 1}):
            graph = _graph()
            report = {}
            _patch(graph, _snapshot(clip_type=bad, sampler=bad, scheduler=bad),
                   report=report)
            self.assertEqual(graph["3"]["inputs"]["type"], "stable_diffusion", bad)
            self.assertEqual(graph["5"]["inputs"]["sampler_name"], "euler", bad)
            self.assertEqual(graph["5"]["inputs"]["scheduler"], "normal", bad)
            self.assertEqual(report["notes"], [], bad)

    def test_values_are_stripped(self):
        graph = _graph()
        _patch(graph, _snapshot(sampler="  euler_ancestral "))
        self.assertEqual(graph["5"]["inputs"]["sampler_name"], "euler_ancestral")

    def test_ksampler_advanced_is_patched(self):
        graph = _graph()
        del graph["5"]
        graph["6"] = {"class_type": "KSamplerAdvanced",
                      "inputs": {"sampler_name": "euler", "scheduler": "normal"}}
        _patch(graph, _snapshot(sampler="heun", scheduler="simple"))
        self.assertEqual(graph["6"]["inputs"]["sampler_name"], "heun")
        self.assertEqual(graph["6"]["inputs"]["scheduler"], "simple")

    def test_no_sampler_and_no_clip_loader_is_silent(self):
        graph = _graph()
        del graph["3"], graph["5"]
        report = {}
        _patch(graph, _snapshot(clip_type="x", sampler="y", scheduler="z"),
               report=report)
        self.assertEqual(report["notes"], [])

    def test_two_samplers_patch_nothing_and_say_so_once(self):
        graph = _graph(**{"6": {"class_type": "KSampler",
                                "inputs": {"sampler_name": "euler",
                                           "scheduler": "normal"}}})
        report = {}
        _patch(graph, _snapshot(sampler="heun", scheduler="simple"),
               report=report)
        for key in ("5", "6"):
            self.assertEqual(graph[key]["inputs"]["sampler_name"], "euler")
            self.assertEqual(graph[key]["inputs"]["scheduler"], "normal")
        self.assertEqual(len(report["notes"]), 1)
        note = report["notes"][0]
        self.assertIn('"KSampler"', note)
        self.assertIn("2", note)
        self.assertIn("sampler / scheduler", note)

    def test_ksampler_plus_advanced_count_as_two(self):
        graph = _graph(**{"6": {"class_type": "KSamplerAdvanced",
                                "inputs": {"sampler_name": "euler",
                                           "scheduler": "normal"}}})
        report = {}
        _patch(graph, _snapshot(sampler="heun"), report=report)
        self.assertEqual(graph["5"]["inputs"]["sampler_name"], "euler")
        self.assertEqual(graph["6"]["inputs"]["sampler_name"], "euler")
        self.assertEqual(len(report["notes"]), 1)
        self.assertIn('"KSampler"', report["notes"][0])
        self.assertIn('"KSamplerAdvanced"', report["notes"][0])

    def test_two_clip_loaders_block_file_and_type_with_one_note(self):
        graph = _graph(**{"7": {"class_type": "PromptForgeClipLoader",
                                "inputs": {"clip": "b.safetensors",
                                           "type": "stable_diffusion"}}})
        report = {}
        _patch(graph, _snapshot(clip="new.safetensors", clip_type="qwen_image"),
               report=report)
        self.assertEqual(graph["3"]["inputs"]["clip"], "old_clip.safetensors")
        self.assertEqual(graph["7"]["inputs"]["type"], "stable_diffusion")
        self.assertEqual(len(report["notes"]), 1)
        self.assertIn("text encoder / text encoder type", report["notes"][0])

    def test_one_ambiguous_group_does_not_block_another(self):
        graph = _graph(**{"6": {"class_type": "KSampler",
                                "inputs": {"sampler_name": "euler",
                                           "scheduler": "normal"}}})
        report = {}
        _patch(graph, _snapshot(clip_type="qwen_image", sampler="heun"),
               report=report)
        self.assertEqual(graph["3"]["inputs"]["type"], "qwen_image")
        self.assertEqual(len(report["notes"]), 1)

    def test_a_link_is_never_overwritten(self):
        graph = _graph()
        graph["5"]["inputs"]["sampler_name"] = ["9", 0]
        graph["3"]["inputs"]["type"] = ["8", 0]
        report = {}
        _patch(graph, _snapshot(clip_type="qwen_image", sampler="heun",
                                scheduler="karras"), report=report)
        self.assertEqual(graph["5"]["inputs"]["sampler_name"], ["9", 0])
        self.assertEqual(graph["3"]["inputs"]["type"], ["8", 0])
        # The unlinked scheduler is still applied.
        self.assertEqual(graph["5"]["inputs"]["scheduler"], "karras")
        self.assertEqual(len(report["notes"]), 2)
        joined = " ".join(report["notes"])
        self.assertIn("sampler_name", joined)
        self.assertIn("linked", joined)

    def test_file_links_are_protected_too(self):
        graph = _graph()
        graph["3"]["inputs"]["clip"] = ["8", 0]
        report = {}
        _patch(graph, _snapshot(clip="new.safetensors"), report=report)
        self.assertEqual(graph["3"]["inputs"]["clip"], ["8", 0])
        self.assertEqual(len(report["notes"]), 1)

    def test_stock_cliploader_is_not_patched(self):
        graph = _graph()
        del graph["3"]
        graph["3"] = {"class_type": "CLIPLoader",
                      "inputs": {"clip_name": "x", "type": "flux"}}
        _patch(graph, _snapshot(clip_type="qwen_image", clip="y.safetensors"))
        self.assertEqual(graph["3"]["inputs"], {"clip_name": "x", "type": "flux"})

    def test_steps_and_cfg_still_go_through_the_connector(self):
        graph = _graph()
        _patch(graph, _snapshot(steps=8, cfg=1.5, sampler="euler"))
        self.assertEqual(graph["1"]["inputs"]["steps"], 8)
        self.assertEqual(graph["1"]["inputs"]["cfg"], 1.5)
        self.assertNotEqual(graph["5"]["inputs"]["steps"], 8)

    def test_old_snapshot_without_the_new_keys_still_patches_files(self):
        snap = {"diffusion_model": "", "clip": "n.safetensors", "vae": "",
                "steps": None, "cfg": None}
        graph = _graph()
        _patch(graph, snap)
        self.assertEqual(graph["3"]["inputs"]["clip"], "n.safetensors")
        self.assertEqual(graph["3"]["inputs"]["type"], "stable_diffusion")


if __name__ == "__main__":
    unittest.main()
