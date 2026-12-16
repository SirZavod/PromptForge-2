"""Session 85, 85.1 (D64/D65): the Models card works without ComfyUI.

Covers the always-present body, the offline note, the file widgets being
the only disabled controls, the row context menu (Rename / Duplicate /
Delete without expanding) and the richer delete confirmation.

Run:
    python -m pytest tests/test_models_offline_session85.py -q
"""
import os
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtCore import QPoint
from PyQt6.QtWidgets import QApplication, QMenu, QMessageBox

import main as main_module
from backend.constants import ACTIVE_LORA_PROFILE_SETTING, CATEGORIES
from backend.file_manager import (
    add_lora_profile,
    init_folders,
    load_lora_profiles,
    set_lora_binding,
    set_lora_source,
)


def _app():
    return QApplication.instance() or QApplication(sys.argv)


_SHARED = {}


def setUpModule():
    _SHARED["app"] = _app()
    _SHARED["root"] = tempfile.mkdtemp(prefix="pf_s85_offline_")
    _SHARED["patch"] = patch.object(
        main_module, "_app_root_dir", lambda: _SHARED["root"])
    _SHARED["patch"].start()
    _SHARED["w"] = main_module.MainWindow()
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


def write_entry(data_dir, category, name):
    folder = os.path.join(data_dir, category)
    os.makedirs(folder, exist_ok=True)
    with open(os.path.join(folder, f"{name}.txt"), "w", encoding="utf-8") as f:
        f.write("tags")


class OfflineCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.w = _SHARED["w"]
        cls.data_dir = cls.w.data_dir
        init_folders(cls.data_dir, CATEGORIES)

    def setUp(self):
        path = os.path.join(self.data_dir, "_lora_profiles.json")
        if os.path.exists(path):
            os.remove(path)
        self.w.settings[ACTIVE_LORA_PROFILE_SETTING] = ""
        self.w.settings_ent_model_filter.clear()
        self.w._expanded_model_ids = set()
        self.w._model_files_state = None
        self.w._model_files_loading = False
        self.w.tab_builder.comfy_connected = False
        self.w._refresh_lora_models_card()

    def tearDown(self):
        self.w.tab_builder.comfy_connected = True
        self.w._refresh_models_card_visibility()

    def add(self, name):
        self.w.settings_ent_lora_new.setText(name)
        self.w.settings_btn_lora_add.click()

    def row_for(self, name):
        return next(row for row in self.w._model_rows.values()
                    if row.preset.get("name") == name)

    def profile_id(self, name):
        return next(p["id"] for p in load_lora_profiles(self.data_dir)
                    if p["name"] == name)


class OfflineCardTests(OfflineCase):
    def test_add_and_rename_work_while_disconnected(self):
        self.add("Anima")
        self.assertIn("Anima", [p["name"] for p in
                                load_lora_profiles(self.data_dir)])
        row = self.row_for("Anima")
        row.set_expanded(True)
        row.name_edit.setText("Anima 2")
        row.name_edit.editingFinished.emit()
        self.assertIn("Anima 2", [p["name"] for p in
                                  load_lora_profiles(self.data_dir)])

    def test_delete_works_while_disconnected(self):
        self.add("Anima")
        row = self.row_for("Anima")
        with patch.object(main_module.themed_message_box, "question",
                          return_value=QMessageBox.StandardButton.Yes):
            row.btn_delete.click()
        self.assertEqual(load_lora_profiles(self.data_dir), [])

    def test_file_widgets_are_the_only_disabled_controls(self):
        self.add("Anima")
        row = self.row_for("Anima")
        row.set_expanded(True)
        self.assertFalse(row.combo_diffusion.isEnabled())
        self.assertFalse(row.combo_sampler.isEnabled())
        self.assertTrue(row.name_edit.isEnabled())
        self.assertTrue(row.edit_steps.isEnabled())
        self.assertTrue(self.w.settings_btn_lora_add.isEnabled())
        self.assertFalse(self.w.lbl_models_offline_note.isHidden())

    def test_connecting_enables_the_file_widgets(self):
        self.add("Anima")
        row = self.row_for("Anima")
        row.set_expanded(True)
        self.w.tab_builder.comfy_connected = True
        self.w._refresh_models_card_visibility()
        self.assertTrue(self.w.lbl_models_offline_note.isHidden())
        # No list was fetched yet, so the picker stays disabled until the
        # provider returns; the offline gate itself is gone.
        self.assertFalse(row.combo_diffusion.isEnabled())
        with patch.object(row, "_file_choices",
                          return_value=(["a.safetensors"], "", True)), \
                patch.object(row, "_choice_states", None):
            row.reload_file_choices()
        self.assertTrue(row.combo_diffusion.isEnabled())


class HeaderMenuTests(OfflineCase):
    def _capture_menu(self, row):
        labels = []

        def fake_exec(menu, *_args, **_kwargs):
            labels.extend(action.text() for action in menu.actions()
                          if not action.isSeparator())
            return None

        with patch.object(QMenu, "exec", fake_exec):
            row._show_header_menu(QPoint(0, 0))
        return labels

    def test_a_model_offers_rename_duplicate_delete(self):
        self.add("Anima")
        labels = self._capture_menu(self.row_for("Anima"))
        self.assertEqual(labels, ["Rename…", "Duplicate", "Delete model…"])

    def test_default_has_no_menu(self):
        with patch.object(QMenu, "exec") as exec_mock:
            self.row_for("Default")._show_header_menu(QPoint(0, 0))
        exec_mock.assert_not_called()

    def test_duplicate_and_delete_actions_emit_their_signals(self):
        self.add("Anima")
        row = self.row_for("Anima")
        seen = []
        row.duplicate_requested.connect(lambda: seen.append("duplicate"))
        row.delete_requested.connect(lambda: seen.append("delete"))

        def trigger(menu, *_args, **_kwargs):
            for action in menu.actions():
                if action.text() in ("Duplicate", "Delete model…"):
                    # Let the action's own trigger fire after capture.
                    action.setData(action.text())
            return None

        captured = {}

        def fake_exec(menu, *_args, **_kwargs):
            captured["menu"] = menu
            return None

        with patch.object(QMenu, "exec", fake_exec):
            row._show_header_menu(QPoint(0, 0))
        with patch.object(main_module.themed_message_box, "question",
                          return_value=QMessageBox.StandardButton.No):
            for action in captured["menu"].actions():
                if action.text() == "Duplicate":
                    action.trigger()
                elif action.text() == "Delete model…":
                    action.trigger()
        self.assertEqual(seen, ["duplicate", "delete"])


class DeleteConfirmationTests(OfflineCase):
    def test_text_names_entries_dependents_and_the_active_fallback(self):
        write_entry(self.data_dir, "characters", "Bob")
        pid = add_lora_profile(self.data_dir, "Anima")["id"]
        other = add_lora_profile(self.data_dir, "Bocchi")["id"]
        set_lora_binding(self.data_dir, "characters", "Bob", pid,
                         "anima.safetensors", 1.0)
        set_lora_source(self.data_dir, other, pid)
        self.w.settings[ACTIVE_LORA_PROFILE_SETTING] = pid
        self.w._refresh_lora_models_card()

        seen = []
        with patch.object(main_module.themed_message_box, "question",
                          lambda *a, **k: seen.append(a[2])
                          or QMessageBox.StandardButton.No):
            self.w._on_lora_model_delete(pid)
        text = seen[0]
        self.assertIn('"Bob"', text)
        self.assertIn('"Bocchi"', text)
        self.assertIn("Same as Default", text)
        self.assertIn("active model", text)
        self.assertIn("switch to Default", text)


if __name__ == "__main__":
    unittest.main()
