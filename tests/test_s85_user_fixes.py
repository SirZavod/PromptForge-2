"""Session 85 user-reported fixes.

Regression tests for two crashes seen by the user:
  * deleting a model raised KeyError('bg_alt') before the confirmation box
    could appear;
  * adding a model whose name already exists raised the same KeyError
    while trying to show the "already exists" warning.

Both came from `themed_message_box` falling back to an incomplete palette
when its parent (MainWindow) had no `.colors`, and TitleBar reading
`bg_alt`. The tests build real themed message boxes through MainWindow's
model handlers with only `exec` patched (so they never block).

Run:
    python -m pytest tests/test_s85_user_fixes.py -q
"""
import os
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtWidgets import QApplication, QDialog, QDialogButtonBox, QLabel, QWidget

import main as main_module
from backend.constants import ACTIVE_LORA_PROFILE_SETTING, CATEGORIES
from backend.file_manager import (
    add_lora_profile,
    init_folders,
    load_lora_profiles,
)
from ui.dialogs import themed_message_box
from ui.dialogs.themed_message_box import _FALLBACK_COLORS, _ThemedMessageBox


def _app():
    return QApplication.instance() or QApplication(sys.argv)


_SHARED = {}


def setUpModule():
    _SHARED["app"] = _app()
    _SHARED["root"] = tempfile.mkdtemp(prefix="pf_s85_fixes_")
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


def capture_dialog(record, result=QDialog.DialogCode.Accepted):
    """Replaces `_ThemedMessageBox.exec`: records the dialog's visible
    label texts and returns `result` without blocking."""
    def run(dialog):
        texts = [label.text() for label in dialog.findChildren(QLabel)
                 if label.text()]
        record.append("\n".join(texts))
        return result
    return run


class PaletteTests(unittest.TestCase):
    def test_fallback_palette_covers_every_key_the_dialog_and_title_bar_use(self):
        # TitleBar.set_colors reads bg_alt, border, fg_dim, bg_card, fg,
        # danger, accent_text; the message box itself reads bg, bg_card,
        # fg, border, accent_hover.
        for key in ("bg", "bg_alt", "bg_card", "fg", "fg_dim", "accent",
                    "accent_hover", "accent_text", "border", "danger"):
            self.assertIn(key, _FALLBACK_COLORS, key)

    def test_message_box_builds_for_a_parent_without_colors(self):
        parent = QWidget()
        self.addCleanup(parent.deleteLater)
        colors = themed_message_box._colors_for(parent)
        dlg = _ThemedMessageBox(
            parent, colors, "warning", "Warning title", "Some text",
            QDialogButtonBox.StandardButton.Ok)
        self.addCleanup(dlg.deleteLater)
        self.assertEqual(dlg.title_bar.lbl_title.text(), "Warning title")

    def test_parent_with_a_partial_palette_is_filled_from_the_fallback(self):
        parent = QWidget()
        self.addCleanup(parent.deleteLater)
        parent.colors = {"bg": "#000000", "fg": "#ffffff"}
        colors = themed_message_box._colors_for(parent)
        self.assertEqual(colors["bg"], "#000000")
        self.assertEqual(colors["fg"], "#ffffff")
        self.assertIn("bg_alt", colors)
        dlg = _ThemedMessageBox(
            parent, colors, "question", "Question", "Body",
            QDialogButtonBox.StandardButton.Yes | QDialogButtonBox.StandardButton.No)
        self.addCleanup(dlg.deleteLater)
        self.assertEqual(dlg.title_bar.lbl_title.text(), "Question")


class MainWindowFixes(unittest.TestCase):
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
        self.w.settings_ent_lora_new.clear()
        self.w._expanded_model_ids = set()
        self.w._refresh_lora_models_card()

    def test_main_window_exposes_the_active_palette(self):
        colors = self.w.colors
        self.assertEqual(colors, self.w._active_colors())
        self.assertIn("bg_alt", colors)
        self.assertIn("danger", colors)

    def test_duplicate_model_add_shows_the_warning_instead_of_crashing(self):
        add_lora_profile(self.data_dir, "12")
        self.w._refresh_lora_models_card()
        self.w.settings_ent_lora_new.setText("12")
        seen = []
        with patch.object(_ThemedMessageBox, "exec",
                          capture_dialog(seen, QDialog.DialogCode.Accepted)):
            self.w._on_lora_model_add()
        self.assertEqual(len(seen), 1)
        self.assertIn('A model named "12" already exists.', seen[0])
        self.assertEqual([p["name"] for p in load_lora_profiles(self.data_dir)],
                         ["12"])
        # The text stays in the field so the user can correct it.
        self.assertEqual(self.w.settings_ent_lora_new.text(), "12")

    def test_delete_confirmation_appears_and_no_keeps_the_model(self):
        pid = add_lora_profile(self.data_dir, "Anima")["id"]
        self.w.settings[ACTIVE_LORA_PROFILE_SETTING] = pid
        self.w._refresh_lora_models_card()
        seen = []
        with patch.object(_ThemedMessageBox, "exec",
                          capture_dialog(seen, QDialog.DialogCode.Rejected)):
            self.w._on_lora_model_delete(pid)
        self.assertEqual(len(seen), 1)
        self.assertIn('Delete the model "Anima"?', seen[0])
        self.assertIn("switch to Default", seen[0])
        self.assertEqual([p["id"] for p in load_lora_profiles(self.data_dir)],
                         [pid])

    def test_delete_confirmation_yes_deletes_the_model(self):
        pid = add_lora_profile(self.data_dir, "Anima")["id"]
        self.w._refresh_lora_models_card()
        seen = []
        with patch.object(_ThemedMessageBox, "exec",
                          capture_dialog(seen, QDialog.DialogCode.Accepted)):
            self.w._on_lora_model_delete(pid)
        self.assertEqual(len(seen), 1)
        self.assertEqual(load_lora_profiles(self.data_dir), [])


if __name__ == "__main__":
    unittest.main()
