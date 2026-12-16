"""Session 85 (D69): model list scale — filter boxes, the 99 cap and the
lazy row body.

The Models card is built from a real MainWindow over a throwaway root;
the Library model selector is exercised on a bare LibraryTab. No
ComfyUI is contacted (`_request_model_files` is stubbed).

Run:
    python -m pytest tests/test_models_filter_session85.py -q
"""
import os
import shutil
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtWidgets import QApplication

import main as main_module
from backend.constants import (
    ACTIVE_LORA_PROFILE_SETTING,
    CATEGORIES,
    MAX_LORA_PROFILES,
    THEMES,
)
from backend.file_manager import add_lora_profile, init_folders
from ui.tabs.library_tab import LibraryTab


def _app():
    return QApplication.instance() or QApplication(sys.argv)


_SHARED = {}


def setUpModule():
    _SHARED["app"] = _app()  # keep the QApplication wrapper alive
    _SHARED["root"] = tempfile.mkdtemp(prefix="pf_s85_filter_")
    _SHARED["patch"] = patch.object(
        main_module, "_app_root_dir", lambda: _SHARED["root"])
    _SHARED["patch"].start()
    _SHARED["w"] = main_module.MainWindow()
    # Never start a real network thread from these tests.
    _SHARED["w"]._request_model_files = lambda: None
    _SHARED["w"]._model_files_loading = False


def tearDownModule():
    w = _SHARED.get("w")
    if w is not None:
        w.close()
        w.deleteLater()
    if "patch" in _SHARED:
        _SHARED["patch"].stop()
    shutil.rmtree(_SHARED.get("root", ""), ignore_errors=True)


class ModelsCardCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.w = _SHARED["w"]
        cls.data_dir = cls.w.data_dir

    def setUp(self):
        path = os.path.join(self.data_dir, "_lora_profiles.json")
        if os.path.exists(path):
            os.remove(path)
        self.w.settings[ACTIVE_LORA_PROFILE_SETTING] = ""
        self.w.settings_ent_model_filter.clear()
        self.w._expanded_model_ids = set()
        self.w._refresh_lora_models_card()

    def add(self, name):
        self.w.settings_ent_lora_new.setText(name)
        self.w.settings_btn_lora_add.click()

    def visible_names(self):
        return [row.preset.get("name") or ""
                for row in self.w._model_rows.values() if not row.isHidden()]

    def row_for(self, name):
        return next(row for row in self.w._model_rows.values()
                    if row.preset.get("name") == name)


class FilterTests(ModelsCardCase):
    def test_filter_is_case_insensitive_and_hides_the_rest(self):
        self.add("Sakura")
        self.add("Nijika")
        self.w.settings_ent_model_filter.setText("SAK")
        # Default is active, so it stays; Sakura matches, Nijika hides.
        self.assertEqual(self.visible_names(), ["Default", "Sakura"])

    def test_clearing_the_filter_shows_every_row_again(self):
        self.add("Sakura")
        self.add("Nijika")
        self.w.settings_ent_model_filter.setText("niji")
        self.assertEqual(self.visible_names(), ["Default", "Nijika"])
        self.w.settings_ent_model_filter.clear()
        self.assertEqual(self.visible_names(), ["Default", "Sakura", "Nijika"])

    def test_active_model_stays_visible_under_a_miss(self):
        self.add("Sakura")
        self.add("Nijika")
        active_id = next(pid for pid, row in self.w._model_rows.items()
                         if row.preset.get("name") == "Nijika")
        self.w.settings[ACTIVE_LORA_PROFILE_SETTING] = active_id
        self.w._refresh_lora_models_card()
        self.w.settings_ent_model_filter.setText("no such model")
        self.assertEqual(self.visible_names(), ["Nijika"])

    def test_default_stays_visible_while_it_is_active(self):
        self.add("Sakura")
        self.w.settings_ent_model_filter.setText("zzz")
        # Default is the active model (empty id); the promise "the active
        # model always stays visible" includes it. The other rows hide.
        self.assertEqual(self.visible_names(), ["Default"])


class CapTests(ModelsCardCase):
    def test_99_models_fit_and_the_button_says_so(self):
        for i in range(MAX_LORA_PROFILES):
            add_lora_profile(self.data_dir, f"M{i:02d}")
        self.w._refresh_lora_models_card()
        self.assertEqual(len(self.w._model_rows), MAX_LORA_PROFILES + 1)
        self.assertFalse(self.w.settings_btn_lora_add.isEnabled())
        self.assertFalse(self.w.settings_ent_lora_new.isEnabled())
        self.assertEqual(self.w.settings_btn_lora_add.toolTip(),
                         "At most 99 models can be added.")

    def test_refresh_with_99_rows_stays_under_the_budget(self):
        for i in range(MAX_LORA_PROFILES):
            add_lora_profile(self.data_dir, f"M{i:02d}")
        started = time.perf_counter()
        self.w._refresh_lora_models_card()
        elapsed = time.perf_counter() - started
        self.assertLess(elapsed, 1.0,
                        f"99-row refresh took {elapsed:.2f}s")


class LazyBodyTests(ModelsCardCase):
    def test_collapsed_rows_do_not_build_their_body(self):
        self.add("Sakura")
        row = self.row_for("Sakura")
        self.assertFalse(row._body_built)
        row.set_expanded(True)
        self.assertTrue(row._body_built)
        self.assertFalse(row.body.isHidden())

    def test_body_attributes_still_build_on_access(self):
        self.add("Sakura")
        row = self.row_for("Sakura")
        self.assertEqual(row.name_edit.text(), "Sakura")
        self.assertTrue(row._body_built)


class LibraryModelFilterTests(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(prefix="pf_s85_libfilter_")
        init_folders(self.d, CATEGORIES)
        self.addCleanup(shutil.rmtree, self.d, ignore_errors=True)
        for name in ("Sakura", "Nijika", "Mio"):
            add_lora_profile(self.d, name)
        self.settings_file = os.path.join(self.d, "_settings.json")
        self.tab = LibraryTab(self.d, THEMES["dark"], {}, self.settings_file)
        self.tab._render_lib_lora_row()

    def _names(self):
        combo = self.tab.combo_lib_lora_model
        return [combo.itemText(i) for i in range(combo.count())]

    def test_filter_reduces_the_combo_items(self):
        self.tab.edit_lib_model_filter.setText("sak")
        # Default is the target the editor is on, so it stays visible.
        self.assertEqual(self._names(), ["Default", "Sakura"])

    def test_clearing_the_filter_restores_every_model(self):
        self.tab.edit_lib_model_filter.setText("sak")
        self.tab.edit_lib_model_filter.clear()
        self.assertEqual(self._names(), ["Default", "Sakura", "Nijika", "Mio"])

    def test_the_selected_model_never_disappears(self):
        combo = self.tab.combo_lib_lora_model
        idx = combo.findText("Mio")
        combo.setCurrentIndex(idx)
        self.tab.edit_lib_model_filter.setText("sak")
        self.assertEqual(self._names(), ["Sakura", "Mio"])
        self.assertEqual(combo.currentText(), "Mio")


if __name__ == "__main__":
    unittest.main()
