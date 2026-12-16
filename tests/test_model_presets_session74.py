"""Session 74 tests: History records the model, and whole-library
export / import round-trips the S69–S73-extra model data.

History (D30): the queue snapshot frozen at click time is stored as an
additive `model` key on the history entry (name, resolved files, text
encoder type, steps, cfg, sampler, scheduler) and rendered inside the
existing "Generation" card. Entries written before this session have no
such key and render exactly as before.

Export / import: presets are matched by id (existing local ids keep
their data), the S73-extra choice fields travel with the record,
`lora_source` survives when its source is imported too and falls back
to Default otherwise, and a new model's `_active_<id>.json` is copied.

Run headless with:
    QT_QPA_PLATFORM=offscreen python -m pytest tests.test_model_presets_session74 -q
"""
import json
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtWidgets import QApplication, QLabel

from backend.constants import (
    ACTIVE_ENTRY_INACTIVE,
    CATEGORIES,
    HISTORY_FILE_NAME,
    LORA_SOURCE_DEFAULT,
    MAX_LORA_PROFILES,
)
from backend.file_manager import (
    LoraProfileError,
    add_lora_profile,
    duplicate_lora_profile,
    export_library,
    extract_library_zip,
    get_model_preset,
    init_folders,
    load_active_map_for,
    load_lora_profiles,
    lora_profiles_path,
    merge_imported_library,
    owner_active_map_path,
    save_library_meta,
    update_lora_profile_fields,
)
from tests.test_builder_lora_models_session67 import ModelCase
from ui.tabs.history_tab import HistoryTab

_APP = None

OLD = "Old\\a.safetensors"
NEW = "New\\a.safetensors"


def setUpModule():
    global _APP
    _APP = QApplication.instance() or QApplication(sys.argv[:1])


def write_entry(data_dir, category, name, text="tags"):
    folder = os.path.join(data_dir, category)
    os.makedirs(folder, exist_ok=True)
    with open(os.path.join(folder, f"{name}.txt"), "w", encoding="utf-8") as f:
        f.write(text)


def write_json(path, data):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def full_snapshot(**overrides):
    data = {
        "model_id": "m1",
        "model_name": "Anima",
        "diffusion_model": "Anima\\anima.safetensors",
        "clip": "t5\\qwen.safetensors",
        "clip_type": "qwen_image",
        "vae": "vae\\ae.safetensors",
        "steps": 8,
        "cfg": 1.5,
        "sampler": "euler",
        "scheduler": "normal",
    }
    data.update(overrides)
    return data


# =====================================================================
#                       History: payload + storage
# =====================================================================
class HistoryCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.d = self._tmp.name
        init_folders(self.d, CATEGORIES)
        self.tab = HistoryTab(self.d)

    def tearDown(self):
        self.tab.deleteLater()
        self._tmp.cleanup()

    def card_texts(self):
        """Every label currently in the Generation card body, in order."""
        texts = []
        layout = self.tab.generation_layout
        for i in range(layout.count()):
            widget = layout.itemAt(i).widget()
            if widget is None:
                continue
            if isinstance(widget, QLabel):
                texts.append(widget.text())
            else:
                texts.extend(lbl.text() for lbl in widget.findChildren(QLabel))
        return texts

    def saved_entry(self, entry_id):
        path = os.path.join(self.d, HISTORY_FILE_NAME)
        with open(path, "r", encoding="utf-8") as f:
            entries = json.load(f)
        return next(entry for entry in entries if entry["id"] == entry_id)


class TestHistoryModelPayload(HistoryCase):
    def test_full_snapshot_becomes_the_model_key(self):
        model = self.tab._history_model_payload(full_snapshot())
        self.assertEqual(model["name"], "Anima")
        self.assertEqual(model["id"], "m1")
        self.assertEqual(model["diffusion_model"], "Anima\\anima.safetensors")
        self.assertEqual(model["clip"], "t5\\qwen.safetensors")
        self.assertEqual(model["clip_type"], "qwen_image")
        self.assertEqual(model["vae"], "vae\\ae.safetensors")
        self.assertEqual(model["steps"], 8)
        self.assertEqual(model["cfg"], 1.5)
        self.assertEqual(model["sampler"], "euler")
        self.assertEqual(model["scheduler"], "normal")

    def test_empty_fields_are_dropped(self):
        model = self.tab._history_model_payload(full_snapshot(
            model_id="", diffusion_model="", clip="  ", clip_type="",
            vae="", sampler="", scheduler="", steps=None, cfg=None))
        self.assertEqual(model, {"name": "Anima"})

    def test_default_name_is_the_fallback(self):
        self.assertEqual(self.tab._history_model_payload({"model_name": ""}),
                         {"name": "Default"})

    def test_no_snapshot_means_no_model_key(self):
        self.assertIsNone(self.tab._history_model_payload(None))
        self.assertIsNone(self.tab._history_model_payload([]))

    def test_wrong_types_are_ignored(self):
        model = self.tab._history_model_payload({
            "model_name": 5,
            "diffusion_model": 7,
            "clip_type": None,
            "steps": True,
            "cfg": "1.5",
            "sampler": "   ",
        })
        self.assertEqual(model, {"name": "Default"})


class TestHistoryEntry(HistoryCase):
    def test_model_is_stored_on_the_entry_and_on_disk(self):
        entry_id = self.tab.add_comfy_history_entry(
            "a prompt", [], seed=1, width=64, height=64, negative_text="bad",
            model_snapshot=full_snapshot())
        entry = self.saved_entry(entry_id)
        self.assertEqual(entry["model"]["name"], "Anima")
        self.assertEqual(entry["model"]["sampler"], "euler")
        self.assertEqual(entry["model"]["clip_type"], "qwen_image")
        self.assertEqual(entry["generation"]["seed"], 1)

    def test_entry_without_snapshot_has_no_model_key(self):
        entry_id = self.tab.add_comfy_history_entry(
            "a prompt", [], seed=1, width=64, height=64, negative_text="")
        self.assertNotIn("model", self.saved_entry(entry_id))

    def test_model_survives_a_reload(self):
        self.tab.add_comfy_history_entry(
            "a prompt", [], seed=1, width=64, height=64, negative_text="",
            model_snapshot=full_snapshot())
        self.tab.deleteLater()
        self.tab = HistoryTab(self.d)
        self.assertEqual(self.tab.history[0]["model"]["name"], "Anima")
        self.assertEqual(self.tab.history[0]["model"]["scheduler"], "normal")

    def test_attach_image_keeps_the_model(self):
        entry_id = self.tab.add_comfy_history_entry(
            "a prompt", [], seed=1, width=64, height=64, negative_text="",
            model_snapshot=full_snapshot())
        self.tab.attach_image_to_history_entry(
            entry_id, "C:\\out\\img.png", "img.png", "", steps=8)
        entry = self.saved_entry(entry_id)
        self.assertEqual(entry["model"]["name"], "Anima")
        self.assertEqual(entry["generation"]["steps"], 8)


class TestHistoryCard(HistoryCase):
    def test_old_entry_renders_only_the_old_rows(self):
        entry = {"id": "x", "generation": {
            "seed": 7, "width": 512, "height": 512,
            "negative_text": "", "steps": 25}}
        self.tab._render_hist_comfy_details(entry)
        self.assertEqual(self.card_texts(), [
            "Resolution: 512×512", "Seed: 7", "Steps: 25"])

    def test_new_entry_shows_the_model_and_its_sampling(self):
        model = self.tab._history_model_payload(full_snapshot())
        entry = {"id": "x", "model": model, "generation": {
            "seed": 7, "width": 512, "height": 512, "negative_text": ""}}
        self.tab._render_hist_comfy_details(entry)
        texts = self.card_texts()
        self.assertIn("Model: Anima", texts)
        self.assertIn("Diffusion model: Anima\\anima.safetensors", texts)
        self.assertIn("Text encoder: t5\\qwen.safetensors", texts)
        self.assertIn("Text encoder type: qwen_image", texts)
        self.assertIn("VAE: vae\\ae.safetensors", texts)
        self.assertIn("CFG: 1.5", texts)
        self.assertIn("Sampler: euler", texts)
        self.assertIn("Scheduler: normal", texts)
        # The run never reported progress, so the preset's Steps is the
        # honest fallback instead of a missing row.
        self.assertIn("Steps: 8", texts)

    def test_reported_steps_win_over_the_preset(self):
        model = self.tab._history_model_payload(full_snapshot(steps=8))
        entry = {"id": "x", "model": model, "generation": {
            "seed": 7, "width": 512, "height": 512,
            "negative_text": "", "steps": 30}}
        self.tab._render_hist_comfy_details(entry)
        texts = self.card_texts()
        self.assertIn("Steps: 30", texts)
        self.assertNotIn("Steps: 8", texts)

    def test_model_only_entry_is_shown(self):
        entry = {"id": "x",
                 "model": self.tab._history_model_payload(full_snapshot())}
        self.tab._render_hist_comfy_details(entry)
        self.assertFalse(self.tab.cards_container.isHidden())
        self.assertIn("Model: Anima", self.card_texts())

    def test_plain_entry_hides_the_details_row(self):
        self.tab._render_hist_comfy_details({"id": "x"})
        self.assertTrue(self.tab.cards_container.isHidden())


# =====================================================================
#                Builder freezes the snapshot into History
# =====================================================================
class _StubHistory:
    def __init__(self):
        self.calls = []

    def add_comfy_history_entry(self, *args, **kwargs):
        self.calls.append((args, kwargs))
        return "history-id"


class TestBuilderHistoryFreeze(ModelCase):
    def _model_with_full_preset(self):
        pid = self.add_model("Anima")
        update_lora_profile_fields(
            self.data_dir, pid,
            diffusion_model="Anima\\anima.safetensors",
            clip="t5\\qwen.safetensors",
            clip_type="qwen_image",
            vae="vae\\ae.safetensors",
            steps=8, cfg=1.5, sampler="euler", scheduler="normal")
        self.activate(pid)
        self.builder.refresh_lora_model()
        return pid

    def test_click_passes_the_frozen_snapshot_to_history(self):
        self._model_with_full_preset()
        stub = _StubHistory()
        self.builder.history_tab = stub
        self.assertEqual(self.press_generate(), 1)
        self.assertEqual(len(stub.calls), 1)
        kwargs = stub.calls[0][1]
        queued = self.builder._comfy_queue[0]["model_snapshot"]
        self.assertEqual(kwargs["model_snapshot"], queued)
        self.assertEqual(queued["clip_type"], "qwen_image")
        self.assertEqual(queued["sampler"], "euler")
        self.assertEqual(queued["scheduler"], "normal")

    def test_switching_the_model_after_the_click_changes_nothing(self):
        first = self._model_with_full_preset()
        stub = _StubHistory()
        self.builder.history_tab = stub
        self.assertEqual(self.press_generate(), 1)
        snapshot = self.builder._comfy_queue[0]["model_snapshot"]

        other = self.add_model("Other")
        update_lora_profile_fields(
            self.data_dir, other, steps=2, cfg=1.0, sampler="dpmpp_2m")
        self.activate(other)
        self.builder.refresh_lora_model()
        self.assertEqual(stub.calls[0][1]["model_snapshot"], snapshot)
        self.assertEqual(snapshot["model_id"], first)
        self.assertEqual(snapshot["steps"], 8)

    def test_default_model_still_records_a_name(self):
        self.activate(None)
        self.builder.refresh_lora_model()
        stub = _StubHistory()
        self.builder.history_tab = stub
        self.assertEqual(self.press_generate(), 1)
        snapshot = stub.calls[0][1]["model_snapshot"]
        self.assertEqual(snapshot["model_name"], "Default")
        self.assertEqual(snapshot["model_id"], "")


# =====================================================================
#                  Export / import round trip (D20 / D30)
# =====================================================================
class ImportExportCase(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.src = tempfile.mkdtemp()
        self.tmp = tempfile.mkdtemp()
        for path in (self.d, self.src, self.tmp):
            init_folders(path, CATEGORIES)
            self.addCleanup(shutil.rmtree, path, ignore_errors=True)

    def do_import(self, report=None):
        zip_path = os.path.join(self.tmp, "lib.zip")
        export_library(self.src, zip_path)
        extracted = os.path.join(self.tmp, "extracted")
        extract_library_zip(zip_path, extracted)
        return merge_imported_library(
            self.d, extracted, CATEGORIES, {},
            os.path.join(self.d, "_folders.json"), report=report)


class TestImportExport(ImportExportCase):
    def test_presets_choices_source_and_owner_active_map_round_trip(self):
        write_entry(self.src, "characters", "Alice")
        write_entry(self.src, "characters", "Bob")
        base = add_lora_profile(self.src, "Base")["id"]
        finetune = add_lora_profile(self.src, "Finetune")["id"]
        update_lora_profile_fields(
            self.src, base,
            diffusion_model="Base\\base.safetensors",
            clip="t5\\qwen.safetensors",
            clip_type="qwen_image",
            vae="vae\\ae.safetensors",
            steps=8, cfg=1.5, sampler="euler", scheduler="normal")
        update_lora_profile_fields(
            self.src, finetune,
            sampler="dpmpp_2m", lora_source=base)
        save_library_meta(self.src, "characters", "Alice",
                          loras={base: {"lora": OLD, "strength": 1.0}})
        save_library_meta(self.src, "characters", "Bob",
                          loras={finetune: {"lora": NEW, "strength": 0.4}})
        write_json(owner_active_map_path(self.src, base), {
            "characters": {"entries": {"Alice": ACTIVE_ENTRY_INACTIVE,
                                       "Bob": ACTIVE_ENTRY_INACTIVE},
                           "folders": []},
        })

        report = {}
        self.do_import(report)
        self.assertEqual({p["id"] for p in report["added_lora_profiles"]},
                         {base, finetune})

        preset = get_model_preset(self.d, base)
        self.assertEqual(preset["diffusion_model"], "Base\\base.safetensors")
        self.assertEqual(preset["clip_type"], "qwen_image")
        self.assertEqual(preset["vae"], "vae\\ae.safetensors")
        self.assertEqual(preset["steps"], 8)
        self.assertEqual(preset["cfg"], 1.5)
        self.assertEqual(preset["sampler"], "euler")
        self.assertEqual(preset["scheduler"], "normal")

        shared = get_model_preset(self.d, finetune)
        self.assertEqual(shared["sampler"], "dpmpp_2m")
        self.assertEqual(shared["lora_source"], base)
        self.assertEqual(shared["list_owner"], base)

        active = load_active_map_for(self.d, base)
        self.assertEqual(active["characters"]["entries"]["Alice"],
                         ACTIVE_ENTRY_INACTIVE)
        self.assertEqual(active["characters"]["entries"]["Bob"],
                         ACTIVE_ENTRY_INACTIVE)
        # A shared model has no Active file of its own (D17/D20).
        self.assertFalse(os.path.exists(owner_active_map_path(self.d, finetune)))

    def test_unknown_source_falls_back_to_default(self):
        write_entry(self.src, "characters", "Alice")
        save_library_meta(self.src, "characters", "Alice",
                          loras={"zz2222": {"lora": NEW, "strength": 1.0}})
        write_json(lora_profiles_path(self.src), {"profiles": [
            {"id": "zz2222", "name": "Orphan", "clip_type": "qwen_image",
             "lora_source": "ghost"},
        ]})
        self.do_import()
        preset = get_model_preset(self.d, "zz2222")
        self.assertEqual(preset["lora_source"], LORA_SOURCE_DEFAULT)
        self.assertEqual(preset["clip_type"], "qwen_image")

    def test_choice_only_default_is_adopted(self):
        write_entry(self.src, "characters", "Alice")
        save_library_meta(self.src, "characters", "Alice", lora=OLD)
        update_lora_profile_fields(self.src, None, clip_type="qwen_image")
        self.do_import()
        self.assertEqual(get_model_preset(self.d)["clip_type"], "qwen_image")

    def test_existing_id_keeps_local_choice_fields(self):
        local = add_lora_profile(self.d, "Local")["id"]
        update_lora_profile_fields(
            self.d, local, sampler="local_sampler", scheduler="local_sched")
        write_entry(self.src, "characters", "Alice")
        save_library_meta(self.src, "characters", "Alice",
                          loras={local: {"lora": NEW, "strength": 1.0}})
        write_json(lora_profiles_path(self.src), {"profiles": [
            {"id": local, "name": "Imported", "sampler": "other_sampler",
             "scheduler": "other_sched"},
        ]})
        self.do_import()
        preset = get_model_preset(self.d, local)
        self.assertEqual(preset["sampler"], "local_sampler")
        self.assertEqual(preset["scheduler"], "local_sched")
        self.assertEqual(load_lora_profiles(self.d)[0]["name"], "Local")


# =====================================================================
#                 Limits and the remaining sweep checks
# =====================================================================
class TestModelLimit(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        init_folders(self.d, CATEGORIES)
        self.addCleanup(shutil.rmtree, self.d, ignore_errors=True)

    def test_ninth_model_is_refused(self):
        for i in range(MAX_LORA_PROFILES):
            add_lora_profile(self.d, f"Model {i + 1}")
        with self.assertRaises(LoraProfileError):
            add_lora_profile(self.d, "One too many")

    def test_duplicate_is_refused_at_the_limit(self):
        for i in range(MAX_LORA_PROFILES):
            add_lora_profile(self.d, f"Model {i + 1}")
        first = load_lora_profiles(self.d)[0]["id"]
        with self.assertRaises(LoraProfileError):
            duplicate_lora_profile(self.d, first)


if __name__ == "__main__":
    unittest.main()
