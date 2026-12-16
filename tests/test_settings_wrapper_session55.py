"""Session 55 — Settings card wiring (Prompt assembly → wrapper).

Headless Qt test. The pure logic is covered in
`tests.test_prompt_wrapper_session55` and the wrapper-row list itself in
`tests.test_prompt_wrappers_ui_session79`; this file keeps the original
end-to-end guarantee: a settings value actually reaches the generated
prompt, and the Settings card on `MainWindow` writes to the same dict the
Builder reads.

Session 79 replaced the old combo with the wrapper list; the three
builder tests below still use the legacy `multi_char_wrapper*` keys on
purpose — they pin the D48 migration.

`_save_settings` is stubbed out for the whole test so the developer's
real `prompt_forge_data/_settings.json` is never touched.

Run:  python -m unittest tests.test_settings_wrapper_session55 -v
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtWidgets import QApplication

_app = QApplication.instance() or QApplication(sys.argv)

from backend.constants import (
    CHARACTER_WRAPPER_PREFIX_SETTING,
    CHARACTER_WRAPPER_SETTING,
    CHARACTER_WRAPPER_SUFFIX_SETTING,
    CATEGORIES,
    PROMPT_WRAPPERS_SETTING,
)
from backend.file_manager import init_folders
from main import MainWindow
from ui.tabs.builder_tab import BuilderTab

COLORS = {
    "bg": "#202020", "bg_alt": "#242424", "bg_card": "#282828",
    "bg_input": "#2c2c2c", "border": "#3a3a3a", "fg": "#f0f0f0",
    "fg_dim": "#9a9a9a", "accent": "#5b8def", "accent_text": "#ffffff",
    "accent_hover": "#6f9bf2", "success": "#4caf50", "danger": "#e05252",
    "warn": "#e0a852", "tree_bg": "#242424", "tree_alt": "#262626",
    "select_bg": "#31445e",
}


class BuilderWiringTests(unittest.TestCase):
    """The Settings key must actually reach the generated prompt."""

    def _builder(self, settings):
        import tempfile
        from pathlib import Path
        root = Path(tempfile.mkdtemp(prefix="pf_s55_builder_"))
        init_folders(str(root), CATEGORIES)
        (root / "characters" / "Alice.txt").write_text("alice tags", encoding="utf-8")
        (root / "characters" / "Bob.txt").write_text("bob tags", encoding="utf-8")
        b = BuilderTab(str(root), COLORS, settings, str(root / "settings.json"))
        for name in ("Alice", "Bob"):
            b.add_character_slot()
            b.active_characters[-1]["char_combo"].set_value(name)
        b._generate_standard_prompt()
        return b.txt_output.toPlainText()

    def test_off_by_default(self):
        self.assertEqual(self._builder({}),
                         "a scene of 2 characters\n\n"
                         "First: alice tags.\nSecond: bob tags.")

    def test_round_setting_reaches_the_prompt(self):
        self.assertEqual(self._builder({CHARACTER_WRAPPER_SETTING: "round"}),
                         "a scene of 2 characters\n\n"
                         "First: (alice tags).\nSecond: (bob tags).")

    def test_custom_setting_reaches_the_prompt(self):
        settings = {
            CHARACTER_WRAPPER_SETTING: "custom",
            CHARACTER_WRAPPER_PREFIX_SETTING: "<",
            CHARACTER_WRAPPER_SUFFIX_SETTING: ">",
        }
        self.assertEqual(self._builder(settings),
                         "a scene of 2 characters\n\n"
                         "First: <alice tags>.\nSecond: <bob tags>.")


class SettingsWrapperCardTests(unittest.TestCase):
    """Session 79: the card is a list; these checks keep it wired to the
    MainWindow settings dict. The detailed row behaviour lives in
    `test_prompt_wrappers_ui_session79`."""

    @classmethod
    def setUpClass(cls):
        cls.w = MainWindow()
        cls.w._save_settings = lambda: None
        cls._original_settings = dict(cls.w.settings)

    @classmethod
    def tearDownClass(cls):
        # Restore in-memory state; the file was never written because
        # _save_settings was stubbed before any control was touched.
        cls.w.settings.clear()
        cls.w.settings.update(cls._original_settings)
        cls.w.close()
        cls.w.deleteLater()

    def setUp(self):
        card = self.w.prompt_wrappers_card
        for row in list(card.rows):
            card.remove_row(row)
        self.w.settings.pop(PROMPT_WRAPPERS_SETTING, None)

    def test_card_starts_with_the_zero_state(self):
        card = self.w.prompt_wrappers_card
        self.assertEqual(card.rows, [])
        self.assertFalse(card.lbl_empty.isHidden())
        self.assertTrue(card.btn_add.isEnabled())
        self.assertEqual(card.btn_add.text(), "Add wrapper")

    def test_typing_a_wrapper_writes_the_shared_settings_dict(self):
        card = self.w.prompt_wrappers_card
        row = card.add_wrapper()
        self.assertEqual(row.scope(), "style")
        row.edit_prefix.setText("<s>")
        row.edit_prefix.editingFinished.emit()
        row.edit_suffix.setText("</s>")
        row.edit_suffix.editingFinished.emit()
        self.assertEqual(
            self.w.settings[PROMPT_WRAPPERS_SETTING],
            [{"scope": "style", "prefix": "<s>", "suffix": "</s>"}])

    def test_used_categories_are_not_offered_by_another_row(self):
        card = self.w.prompt_wrappers_card
        first = card.add_wrapper()
        second = card.add_wrapper()
        self.assertEqual((first.scope(), second.scope()), ("style", "character"))
        self.assertNotIn("style", second.available_scopes())
        self.assertNotIn("character", first.available_scopes())
        self.assertIn("style", first.available_scopes())
        self.assertIn("character", second.available_scopes())

    def test_apply_is_only_shown_for_character_scopes(self):
        card = self.w.prompt_wrappers_card
        row = card.add_wrapper()          # Style
        self.assertTrue(row.combo_apply.isHidden())
        row.combo_scope.setCurrentIndex(
            row.combo_scope.findData("character_outfit"))
        self.assertFalse(row.combo_apply.isHidden())
        self.assertEqual(row.apply_value(), "multiple")

    def test_removing_the_last_row_returns_to_the_zero_state(self):
        card = self.w.prompt_wrappers_card
        row = card.add_wrapper()
        row.edit_prefix.setText("[")
        row.edit_prefix.editingFinished.emit()
        self.assertEqual(len(self.w.settings[PROMPT_WRAPPERS_SETTING]), 1)
        card.remove_row(row)
        self.assertEqual(self.w.settings[PROMPT_WRAPPERS_SETTING], [])
        self.assertFalse(card.lbl_empty.isHidden())

    def test_builder_shares_the_cards_settings_dict(self):
        """The Builder and the card share one settings dict, which is what
        makes the S79 live-save work; no reload call exists to forget."""
        self.assertIs(self.w.tab_builder.settings, self.w.settings)
        self.assertIs(self.w.prompt_wrappers_card.settings, self.w.settings)



if __name__ == "__main__":
    unittest.main()
