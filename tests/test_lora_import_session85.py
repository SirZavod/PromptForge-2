"""Session 85, 85.2 (D66/D67): export and import of model presets.

Backend tests drive `merge_imported_library` over real zips; the UI tests
check the words the import report actually shows. No ComfyUI is needed:
the local lists are passed as a plain `collect_model_files` state.

Run:
    python -m pytest tests/test_lora_import_session85.py -q
"""
import json
import os
import shutil
import sys
import tempfile
import unittest
import zipfile
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtWidgets import QApplication, QFileDialog

from backend.constants import CATEGORIES, THEMES
from backend.file_manager import (
    export_library,
    extract_library_zip,
    get_model_preset,
    init_folders,
    load_library_meta,
    load_lora_profiles,
    merge_imported_library,
    rename_lora_profile,
    save_library_meta,
    save_lora_profiles,
    update_lora_profile_fields,
)
from ui.dialogs.library_export_import_dialog import LibraryExportImportDialog
from ui.tabs.library_tab import LibraryTab

MODEL_FILE = "anima.safetensors"
DEFAULT_FILE = "default.safetensors"
ENTRY_LORA = "loras/anima.safetensors"

OK_STATE = {
    "status": "ok",
    "files": {"diffusion": [MODEL_FILE, DEFAULT_FILE],
              "clip": ["t5xxl.safetensors"],
              "vae": ["ae.safetensors"]},
    "choices": {"clip_type": ["qwen_image"],
                "sampler": ["euler"],
                "scheduler": ["normal"]},
    "message": "",
}


def _write_entry(data_dir, category, name):
    folder = os.path.join(data_dir, category)
    os.makedirs(folder, exist_ok=True)
    with open(os.path.join(folder, f"{name}.txt"), "w", encoding="utf-8") as f:
        f.write("tags")


_SHARED = {}


def setUpModule():
    # Keep the wrapper alive for the whole module: a discarded
    # QApplication wrapper tears the C++ app down under pytest.
    _SHARED["app"] = QApplication.instance() or QApplication(sys.argv)


def tearDownModule():
    _SHARED.clear()


def _wait_io(tab, timeout=15.0):
    """Session 90: import now runs on a worker thread; pump the event loop
    until the tab is idle so the report is filled before we assert."""
    import time
    deadline = time.time() + timeout
    while getattr(tab, "_io_worker", None) is not None and time.time() < deadline:
        QApplication.processEvents()
        time.sleep(0.01)
    QApplication.processEvents()


class ImportCase(unittest.TestCase):
    def setUp(self):
        self.dest = tempfile.mkdtemp(prefix="pf_s85_dest_")
        self.src = tempfile.mkdtemp(prefix="pf_s85_src_")
        self.tmp = tempfile.mkdtemp(prefix="pf_s85_tmp_")
        init_folders(self.dest, CATEGORIES)
        init_folders(self.src, CATEGORIES)
        self.addCleanup(shutil.rmtree, self.dest, ignore_errors=True)
        self.addCleanup(shutil.rmtree, self.src, ignore_errors=True)
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)

    def make_source(self, profiles, loras, default_fields=None):
        _write_entry(self.src, "characters", "Alice")
        save_library_meta(self.src, "characters", "Alice", loras=loras)
        save_lora_profiles(self.src, profiles)
        if default_fields:
            update_lora_profile_fields(self.src, None, **default_fields)

    def source_zip(self):
        zip_path = os.path.join(self.tmp, "library.zip")
        export_library(self.src, zip_path)
        return zip_path

    def do_import(self, model_files=None, report=None):
        zip_path = self.source_zip()
        extracted = os.path.join(self.tmp, "extracted")
        extract_library_zip(zip_path, extracted)
        return merge_imported_library(
            self.dest, extracted, CATEGORIES, {},
            os.path.join(self.dest, "_folders.json"),
            report=report, model_files=model_files)


class ExportTests(ImportCase):
    def test_export_carries_every_preset_field(self):
        save_lora_profiles(self.src, [{
            "id": "zz1111", "name": "Anima",
            "diffusion_model": MODEL_FILE, "clip": "t5xxl.safetensors",
            "vae": "ae.safetensors", "clip_type": "qwen_image",
            "sampler": "euler", "scheduler": "normal", "steps": 8, "cfg": 1.5,
        }])
        update_lora_profile_fields(
            self.src, None, diffusion_model=DEFAULT_FILE, steps=20)
        with zipfile.ZipFile(self.source_zip()) as archive:
            raw = json.loads(archive.read("_lora_profiles.json"))
        self.assertEqual(raw["profiles"][0]["diffusion_model"], MODEL_FILE)
        self.assertEqual(raw["profiles"][0]["clip"], "t5xxl.safetensors")
        self.assertEqual(raw["profiles"][0]["vae"], "ae.safetensors")
        self.assertEqual(raw["profiles"][0]["clip_type"], "qwen_image")
        self.assertEqual(raw["profiles"][0]["sampler"], "euler")
        self.assertEqual(raw["profiles"][0]["scheduler"], "normal")
        self.assertEqual(raw["profiles"][0]["steps"], 8)
        self.assertEqual(raw["profiles"][0]["cfg"], 1.5)
        self.assertEqual(raw["default"]["diffusion_model"], DEFAULT_FILE)
        self.assertEqual(raw["default"]["steps"], 20)


class ImportPresetTests(ImportCase):
    def test_import_into_an_empty_library_restores_presets(self):
        self.make_source([{
            "id": "zz1111", "name": "Anima",
            "diffusion_model": MODEL_FILE, "clip": "t5xxl.safetensors",
            "vae": "ae.safetensors", "clip_type": "qwen_image",
            "sampler": "euler", "scheduler": "normal", "steps": 8, "cfg": 1.5,
        }], {"zz1111": {"lora": ENTRY_LORA, "strength": 0.7}})
        report = {}
        self.do_import(OK_STATE, report)
        preset = get_model_preset(self.dest, "zz1111")
        self.assertEqual(preset["name"], "Anima")
        self.assertEqual(preset["diffusion_model"], MODEL_FILE)
        self.assertEqual(preset["clip"], "t5xxl.safetensors")
        self.assertEqual(preset["vae"], "ae.safetensors")
        self.assertEqual(preset["clip_type"], "qwen_image")
        self.assertEqual(preset["sampler"], "euler")
        self.assertEqual(preset["scheduler"], "normal")
        self.assertEqual(preset["steps"], 8)
        self.assertEqual(preset["cfg"], 1.5)
        self.assertFalse(preset["incomplete"])
        self.assertEqual(report["reset_preset_fields"], [])
        self.assertEqual(report["placeholder_lora_profiles"], [])

    def test_existing_id_keeps_all_local_values(self):
        save_lora_profiles(self.dest, [{"id": "zz1111", "name": "Mine"}])
        update_lora_profile_fields(
            self.dest, "zz1111", diffusion_model=DEFAULT_FILE, steps=30)
        self.make_source([{
            "id": "zz1111", "name": "Archive",
            "diffusion_model": MODEL_FILE, "steps": 8,
        }], {"zz1111": {"lora": ENTRY_LORA, "strength": 1.0}})
        self.do_import(OK_STATE)
        preset = get_model_preset(self.dest, "zz1111")
        self.assertEqual(preset["name"], "Mine")
        self.assertEqual(preset["diffusion_model"], DEFAULT_FILE)
        self.assertEqual(preset["steps"], 30)

    def test_duplicate_names_gain_a_suffix(self):
        save_lora_profiles(self.dest, [{"id": "loc111", "name": "Anima"}])
        self.make_source([{"id": "zz1111", "name": "Anima"}],
                         {"zz1111": {"lora": ENTRY_LORA, "strength": 1.0}})
        self.do_import(OK_STATE)
        names = sorted(p["name"] for p in load_lora_profiles(self.dest))
        self.assertEqual(names, ["Anima", "Anima (2)"])

    def test_disconnected_keeps_values_and_reports_them_unchecked(self):
        self.make_source([{
            "id": "zz1111", "name": "Anima",
            "diffusion_model": MODEL_FILE, "sampler": "unknown",
        }], {"zz1111": {"lora": ENTRY_LORA, "strength": 1.0}})
        report = {}
        self.do_import({}, report)
        preset = get_model_preset(self.dest, "zz1111")
        self.assertEqual(preset["diffusion_model"], MODEL_FILE)
        self.assertEqual(preset["sampler"], "unknown")
        self.assertEqual(report["reset_preset_fields"], [])
        fields = {row["field"] for row in report["unchecked_preset_fields"]}
        self.assertEqual(fields, {"diffusion_model", "sampler"})

    def test_missing_path_resets_to_the_default_value(self):
        self.make_source([{
            "id": "zz1111", "name": "Anima",
            "diffusion_model": "gone.safetensors",
        }], {"zz1111": {"lora": ENTRY_LORA, "strength": 1.0}},
            default_fields={"diffusion_model": DEFAULT_FILE})
        report = {}
        self.do_import(OK_STATE, report)
        preset = get_model_preset(self.dest, "zz1111")
        self.assertEqual(preset["diffusion_model"], DEFAULT_FILE)
        self.assertEqual(report["reset_preset_fields"], [{
            "model": "Anima", "field": "diffusion_model",
            "old": "gone.safetensors", "new": DEFAULT_FILE}])

    def test_missing_choice_resets_to_the_default_choice(self):
        self.make_source([{
            "id": "zz1111", "name": "Anima", "sampler": "dpmpp_2m",
        }], {"zz1111": {"lora": ENTRY_LORA, "strength": 1.0}},
            default_fields={"sampler": "euler"})
        report = {}
        self.do_import(OK_STATE, report)
        preset = get_model_preset(self.dest, "zz1111")
        self.assertEqual(preset["sampler"], "euler")
        self.assertEqual(report["reset_preset_fields"][0]["field"], "sampler")

    def test_a_file_in_a_subfolder_matches_by_basename(self):
        self.make_source([{
            "id": "zz1111", "name": "Anima",
            "diffusion_model": "old_folder/anima.safetensors",
        }], {"zz1111": {"lora": ENTRY_LORA, "strength": 1.0}})
        report = {}
        self.do_import(OK_STATE, report)
        preset = get_model_preset(self.dest, "zz1111")
        self.assertEqual(preset["diffusion_model"],
                         "old_folder/anima.safetensors")
        self.assertEqual(report["reset_preset_fields"], [])

    def test_adopted_default_is_validated_against_the_local_lists(self):
        self.make_source([], {},
                         default_fields={"diffusion_model": "gone.safetensors"})
        report = {}
        self.do_import(OK_STATE, report)
        preset = get_model_preset(self.dest)
        # Adopted from the archive, then reset to "" (its own fallback).
        self.assertEqual(preset["diffusion_model"], "")
        self.assertEqual(report["reset_preset_fields"], [{
            "model": "Default", "field": "diffusion_model",
            "old": "gone.safetensors", "new": ""}])


class PlaceholderTests(ImportCase):
    def test_a_missing_definition_becomes_a_placeholder(self):
        self.make_source([], {"ghost": {"lora": ENTRY_LORA, "strength": 1.0}})
        report = {}
        self.do_import(OK_STATE, report)
        self.assertEqual(load_lora_profiles(self.dest),
                         [{"id": "ghost", "name": "Imported model ghost"}])
        self.assertEqual(report["placeholder_lora_profiles"],
                         [{"id": "ghost", "name": "Imported model ghost"}])
        self.assertEqual(report["kept_lora_bindings"], 1)
        meta = load_library_meta(self.dest, "characters", "Alice")
        self.assertEqual(meta["loras"]["ghost"]["lora"], ENTRY_LORA)
        self.assertTrue(get_model_preset(self.dest, "ghost")["incomplete"])

    def test_rename_clears_the_incomplete_flag(self):
        self.make_source([], {"ghost": {"lora": ENTRY_LORA, "strength": 1.0}})
        self.do_import(OK_STATE)
        rename_lora_profile(self.dest, "ghost", "Anima 2.9b")
        preset = get_model_preset(self.dest, "ghost")
        self.assertEqual(preset["name"], "Anima 2.9b")
        self.assertFalse(preset["incomplete"])
        with open(os.path.join(self.dest, "_lora_profiles.json"),
                  encoding="utf-8") as f:
            raw = json.load(f)
        self.assertNotIn("incomplete", raw["profiles"][0])

    def test_placeholder_never_duplicates_an_existing_name(self):
        save_lora_profiles(self.dest, [{"id": "loc111",
                                        "name": "Imported model ghost"}])
        self.make_source([], {"ghost": {"lora": ENTRY_LORA, "strength": 1.0}})
        self.do_import(OK_STATE)
        names = sorted(p["name"] for p in load_lora_profiles(self.dest))
        self.assertEqual(names, ["Imported model ghost",
                                 "Imported model ghost (2)"])


class ReportTests(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="pf_s85_report_")
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
        self.dest = os.path.join(self.root, "dest")
        self.src = os.path.join(self.root, "src")
        self.tmp = os.path.join(self.root, "tmp")
        for path in (self.dest, self.src, self.tmp):
            os.makedirs(path)
        init_folders(self.dest, CATEGORIES)
        init_folders(self.src, CATEGORIES)

    def _build(self, profiles, loras, default_fields=None):
        _write_entry(self.src, "characters", "Alice")
        save_library_meta(self.src, "characters", "Alice", loras=loras)
        save_lora_profiles(self.src, profiles)
        if default_fields:
            update_lora_profile_fields(self.src, None, **default_fields)
        zip_path = os.path.join(self.tmp, "library.zip")
        export_library(self.src, zip_path)
        return zip_path

    def _import_via_tab(self, zip_path, state):
        tab = LibraryTab(self.dest, THEMES["dark"], {},
                         os.path.join(self.root, "_settings.json"))
        tab.model_files_provider = lambda: state
        seen = []
        with patch.object(QFileDialog, "getOpenFileName",
                          return_value=(zip_path, "Zip archive (*.zip)")), \
                patch.object(LibraryExportImportDialog, "show_report",
                             lambda _parent, _title, text: seen.append(text)):
            tab.import_library()
            _wait_io(tab)
        tab.deleteLater()
        self.assertEqual(len(seen), 1)
        return seen[0]

    def test_report_names_added_models_and_reset_fields(self):
        zip_path = self._build([{
            "id": "zz1111", "name": "Anima",
            "diffusion_model": "gone.safetensors",
        }], {"zz1111": {"lora": ENTRY_LORA, "strength": 1.0}},
            default_fields={"diffusion_model": DEFAULT_FILE})
        text = self._import_via_tab(zip_path, OK_STATE)
        self.assertIn("Added LoRA models: Anima", text)
        self.assertIn('Reset fields on "Anima": diffusion model was '
                      '"gone.safetensors"', text)
        self.assertNotIn("Placeholder", text)

    def test_report_names_placeholders_and_kept_bindings(self):
        zip_path = self._build([], {"ghost": {"lora": ENTRY_LORA,
                                             "strength": 1.0}})
        text = self._import_via_tab(zip_path, OK_STATE)
        self.assertIn("Placeholder models (no definition in the archive): "
                      "Imported model ghost", text)
        self.assertIn("Bindings kept for 1 entry", text)

    def test_report_says_paths_were_not_checked_offline(self):
        zip_path = self._build([{
            "id": "zz1111", "name": "Anima",
            "diffusion_model": MODEL_FILE,
        }], {"zz1111": {"lora": ENTRY_LORA, "strength": 1.0}})
        text = self._import_via_tab(zip_path, {})
        self.assertIn("Preset paths not checked (ComfyUI offline): "
                      "1 value kept as imported.", text)


if __name__ == "__main__":
    unittest.main()
