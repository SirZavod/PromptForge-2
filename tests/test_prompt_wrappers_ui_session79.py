"""Session 79 — Settings UI: the Prompt assembly card (D55).

Three layers:

1. `PromptPairRow` on its own: categories, Apply visibility, values and
   the two signals. The same row is reused by the Session 80 marker
   editor, so the marker shape (Verify, no Apply) is pinned here too.
2. `PromptWrappersCard`: zero state, add / remove, unique categories,
   live save into the shared settings dict, and the D48 legacy display
   (shown, never written until the user edits).
3. End to end: rows built through the card change what the Builder
   generates on the next click, with no restart or reload call.

Run:  python -m pytest tests/test_prompt_wrappers_ui_session79.py -q
"""
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtWidgets import QApplication

_app = QApplication.instance() or QApplication(sys.argv)

from backend.constants import (
    CATEGORIES,
    LLM_APPLY_ALWAYS,
    LLM_APPLY_MULTIPLE,
    LLM_SCOPES,
    PROMPT_WRAPPERS_SETTING,
)
from backend.file_manager import init_folders, load_json, save_json
from ui.tabs.builder_tab import BuilderTab
from ui.widgets.prompt_pair_row import PromptPairRow
from ui.widgets.prompt_wrappers_card import PromptWrappersCard

COLORS = {
    "bg": "#202020", "bg_alt": "#242424", "bg_card": "#282828",
    "bg_input": "#2c2c2c", "border": "#3a3a3a", "fg": "#f0f0f0",
    "fg_dim": "#9a9a9a", "accent": "#5b8def", "accent_text": "#ffffff",
    "accent_hover": "#6f9bf2", "success": "#4caf50", "danger": "#e05252",
    "warn": "#e0a852", "tree_bg": "#242424", "tree_alt": "#262626",
    "select_bg": "#31445e",
}


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


def edit(row, prefix=None, suffix=None):
    """Types into a row the way a user does: set the text, then leave the
    field (which is what triggers the live save)."""
    if prefix is not None:
        row.edit_prefix.setText(prefix)
        row.edit_prefix.editingFinished.emit()
    if suffix is not None:
        row.edit_suffix.setText(suffix)
        row.edit_suffix.editingFinished.emit()


def make_card(test, settings=None):
    settings = {} if settings is None else settings
    calls = []
    card = PromptWrappersCard(settings, on_change=lambda: calls.append(1))
    card.setParent(None)
    test.addCleanup(card.deleteLater)
    return card, settings, calls


class RowTests(unittest.TestCase):
    def make_row(self, **kwargs):
        row = PromptPairRow("style", **kwargs)
        self.addCleanup(row.deleteLater)
        return row

    def test_scope_combo_lists_every_category(self):
        row = self.make_row()
        self.assertEqual(row.available_scopes(), list(LLM_SCOPES))
        self.assertEqual(row.scope(), "style")

    def test_apply_combo_exists_and_starts_at_multiple(self):
        row = self.make_row(allow_apply=True)
        self.assertIsNotNone(row.combo_apply)
        self.assertEqual(row.apply_value(), "")  # Style carries no Apply
        row.combo_scope.setCurrentIndex(row.combo_scope.findData("character"))
        self.assertFalse(row.combo_apply.isHidden())
        self.assertEqual(row.apply_value(), LLM_APPLY_MULTIPLE)

    def test_apply_combo_is_hidden_for_other_scopes(self):
        row = self.make_row(allow_apply=True)
        self.assertTrue(row.combo_apply.isHidden())
        self.assertEqual(row.apply_value(), "")
        row.combo_scope.setCurrentIndex(row.combo_scope.findData("scenario"))
        self.assertTrue(row.combo_apply.isHidden())

    def test_unknown_apply_falls_back_to_multiple(self):
        row = PromptPairRow("character", "(", ")", apply="banana")
        self.addCleanup(row.deleteLater)
        self.assertEqual(row.apply_value(), LLM_APPLY_MULTIPLE)

    def test_marker_shape_has_verify_and_no_apply(self):
        row = PromptPairRow("character", "[[", "]]", verify=True,
                            allow_apply=False, allow_verify=True)
        self.addCleanup(row.deleteLater)
        self.assertIsNone(row.combo_apply)
        self.assertTrue(row.check_verify.isChecked())
        self.assertEqual(row.values(),
                         {"scope": "character", "prefix": "[[",
                          "suffix": "]]", "verify": True})

    def test_marker_verify_toggle_reports_a_change(self):
        row = PromptPairRow("style", "", "", allow_apply=False,
                            allow_verify=True)
        self.addCleanup(row.deleteLater)
        seen = []
        row.changed.connect(lambda: seen.append(1))
        row.check_verify.setChecked(True)
        self.assertEqual(seen, [1])
        self.assertTrue(row.values()["verify"])

    def test_wrapper_values_never_carry_verify(self):
        row = self.make_row(allow_apply=True)
        edit(row, "<s>", "</s>")
        self.assertEqual(row.values(),
                         {"scope": "style", "prefix": "<s>", "suffix": "</s>"})

    def test_set_available_scopes_keeps_the_current_selection(self):
        row = self.make_row()
        row.set_available_scopes(["scenario", "tools"])
        self.assertEqual(row.scope(), "style")
        self.assertEqual(row.available_scopes(), ["style", "scenario", "tools"])

    def test_signals(self):
        row = self.make_row()
        changed = []
        removed = []
        row.changed.connect(lambda: changed.append(1))
        row.remove_requested.connect(lambda: removed.append(1))
        edit(row, prefix="<")
        row.combo_scope.setCurrentIndex(row.combo_scope.findData("scenario"))
        row.btn_remove.click()
        self.assertEqual(len(changed), 2)
        self.assertEqual(removed, [1])


class CardTests(unittest.TestCase):
    def test_zero_state_and_no_write_on_open(self):
        card, settings, calls = make_card(self)
        self.assertEqual(card.rows, [])
        self.assertFalse(card.lbl_empty.isHidden())
        self.assertTrue(card.btn_add.isEnabled())
        self.assertEqual(card.btn_add.text(), "Add wrapper")
        self.assertNotIn(PROMPT_WRAPPERS_SETTING, settings)
        self.assertEqual(calls, [])

    def test_add_wrapper_starts_at_the_first_free_category(self):
        card, settings, calls = make_card(self)
        row = card.add_wrapper()
        self.assertEqual(row.scope(), "style")
        self.assertTrue(card.lbl_empty.isHidden())
        # A brand-new row is blank, and blank rows are not persisted.
        self.assertEqual(settings[PROMPT_WRAPPERS_SETTING], [])
        self.assertEqual(len(calls), 1)

    def test_typing_a_half_pair_is_persisted_and_kept(self):
        card, settings, _ = make_card(self)
        row = card.add_wrapper()
        edit(row, prefix="<")
        self.assertEqual(settings[PROMPT_WRAPPERS_SETTING],
                         [{"scope": "style", "prefix": "<", "suffix": ""}])
        edit(row, suffix=">")
        self.assertEqual(settings[PROMPT_WRAPPERS_SETTING],
                         [{"scope": "style", "prefix": "<", "suffix": ">"}])

    def test_a_blank_row_never_hides_a_filled_one(self):
        card, settings, _ = make_card(self)
        first = card.add_wrapper()
        edit(first, "[", "]")
        second = card.add_wrapper()
        self.assertEqual(len(card.rows), 2)
        self.assertEqual(len(settings[PROMPT_WRAPPERS_SETTING]), 1)
        card.remove_row(first)
        self.assertEqual(settings[PROMPT_WRAPPERS_SETTING], [])
        self.assertEqual(card.rows, [second])

    def test_used_categories_are_taken_away_from_the_other_rows(self):
        card, _, _ = make_card(self)
        first = card.add_wrapper()
        second = card.add_wrapper()
        self.assertEqual((first.scope(), second.scope()), ("style", "character"))
        self.assertNotIn("style", second.available_scopes())
        self.assertNotIn("character", first.available_scopes())
        self.assertIn("style", first.available_scopes())
        self.assertIn("character", second.available_scopes())
        # Moving the second row frees "character" for the first one and
        # takes "scenario" away from it.
        second.combo_scope.setCurrentIndex(
            second.combo_scope.findData("scenario"))
        self.assertIn("character", first.available_scopes())
        self.assertNotIn("scenario", first.available_scopes())

    def test_seven_categories_are_not_possible(self):
        card, _, _ = make_card(self)
        for _ in range(len(LLM_SCOPES)):
            self.assertIsNotNone(card.add_wrapper())
        self.assertEqual(len(card.rows), len(LLM_SCOPES))
        self.assertFalse(card.btn_add.isEnabled())
        self.assertIsNone(card.add_wrapper())

    def test_apply_is_only_available_on_character_scopes(self):
        card, settings, _ = make_card(self)
        row = card.add_wrapper()
        self.assertTrue(row.combo_apply.isHidden())
        row.combo_scope.setCurrentIndex(row.combo_scope.findData("character"))
        self.assertFalse(row.combo_apply.isHidden())
        edit(row, "<c>", "</c>")
        self.assertEqual(settings[PROMPT_WRAPPERS_SETTING][0]["apply"],
                         LLM_APPLY_MULTIPLE)
        row.combo_apply.setCurrentIndex(
            row.combo_apply.findData(LLM_APPLY_ALWAYS))
        self.assertEqual(settings[PROMPT_WRAPPERS_SETTING][0]["apply"],
                         LLM_APPLY_ALWAYS)
        row.combo_scope.setCurrentIndex(row.combo_scope.findData("style"))
        self.assertTrue(row.combo_apply.isHidden())
        self.assertNotIn("apply", settings[PROMPT_WRAPPERS_SETTING][0])

    def test_remove_all_rows_returns_to_the_zero_state(self):
        card, settings, _ = make_card(self)
        row = card.add_wrapper()
        edit(row, "[", "]")
        card.remove_row(row)
        self.assertEqual(settings[PROMPT_WRAPPERS_SETTING], [])
        self.assertFalse(card.lbl_empty.isHidden())
        self.assertTrue(card.btn_add.isEnabled())

    def test_a_saved_list_is_rendered_as_rows_without_writing(self):
        saved = [
            {"scope": "style", "prefix": "<s>", "suffix": "</s>"},
            {"scope": "character", "prefix": "<c>", "suffix": "</c>",
             "apply": "always"},
        ]
        settings = {PROMPT_WRAPPERS_SETTING: saved}
        card, settings, calls = make_card(self, settings)
        self.assertEqual([row.values() for row in card.rows], saved)
        self.assertTrue(card.lbl_empty.isHidden())
        self.assertEqual(calls, [])

    def test_legacy_pair_is_displayed_but_not_written(self):
        settings = {"multi_char_wrapper": "square"}
        card, settings, calls = make_card(self, settings)
        self.assertEqual(len(card.rows), 1)
        row = card.rows[0]
        self.assertEqual(row.scope(), "character_outfit")
        self.assertEqual((row.edit_prefix.text(), row.edit_suffix.text()),
                         ("[", "]"))
        self.assertEqual(row.apply_value(), LLM_APPLY_MULTIPLE)
        self.assertNotIn(PROMPT_WRAPPERS_SETTING, settings)
        self.assertEqual(calls, [])

    def test_editing_a_legacy_row_materialises_the_list(self):
        settings = {"multi_char_wrapper": "square"}
        card, settings, _ = make_card(self, settings)
        edit(card.rows[0], prefix="[[")
        self.assertEqual(
            settings[PROMPT_WRAPPERS_SETTING],
            [{"scope": "character_outfit", "prefix": "[[", "suffix": "]",
              "apply": LLM_APPLY_MULTIPLE}])
        # D48: the old keys are left untouched.
        self.assertEqual(settings["multi_char_wrapper"], "square")

    def test_legacy_custom_with_one_half_is_off(self):
        settings = {"multi_char_wrapper": "custom",
                    "multi_char_wrapper_prefix": "<"}
        card, _, calls = make_card(self, settings)
        self.assertEqual(card.rows, [])
        self.assertEqual(calls, [])

    def test_legacy_rows_do_not_block_the_other_categories(self):
        settings = {"multi_char_wrapper": "round"}
        card, _, _ = make_card(self, settings)
        second = card.add_wrapper()
        self.assertEqual(second.scope(), "style")
        self.assertNotIn("character_outfit", second.available_scopes())
        self.assertNotIn("style", card.rows[0].available_scopes())

    def test_the_callback_writes_the_whole_settings_file(self):
        folder = tempfile.mkdtemp(prefix="pf_s79_file_")
        self.addCleanup(shutil.rmtree, folder, True)
        path = os.path.join(folder, "_settings.json")
        settings = {"theme": "dark"}
        card = PromptWrappersCard(
            settings, on_change=lambda: save_json(path, settings))
        self.addCleanup(card.deleteLater)
        row = card.add_wrapper()
        edit(row, "<s>", "</s>")
        data = load_json(path, {})
        self.assertEqual(data["theme"], "dark")
        self.assertEqual(data[PROMPT_WRAPPERS_SETTING],
                         [{"scope": "style", "prefix": "<s>", "suffix": "</s>"}])

    def test_a_second_card_reads_back_what_the_first_saved(self):
        settings = {}
        first, settings, _ = make_card(self, settings)
        row = first.add_wrapper()
        edit(row, "{", "}")
        second, _, calls = make_card(self, settings)
        self.assertEqual([r.values() for r in second.rows],
                         [{"scope": "style", "prefix": "{", "suffix": "}"}])
        self.assertEqual(calls, [])


class BuilderIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.data_dir = tempfile.mkdtemp(prefix="pf_s79_builder_")
        self.addCleanup(shutil.rmtree, self.data_dir, True)
        init_folders(self.data_dir, CATEGORIES)
        _write(os.path.join(self.data_dir, "characters", "Alice.txt"),
               "alice tags")
        _write(os.path.join(self.data_dir, "characters", "Bob.txt"),
               "bob tags")
        _write(os.path.join(self.data_dir, "styles", "Anime.txt"),
               "anime style")
        _write(os.path.join(self.data_dir, "scenarios", "Beach.txt"),
               "on a beach")
        self.settings = {}
        self.saved = []
        self.card = PromptWrappersCard(
            self.settings, on_change=lambda: self.saved.append(1))
        self.addCleanup(self.card.deleteLater)
        self.builder = BuilderTab(
            self.data_dir, COLORS, self.settings,
            os.path.join(self.data_dir, "settings.json"))
        self.builder.combo_style.set_value("Anime")
        self.builder.combo_scenario.set_value("Beach")

    def add_character(self, name):
        self.builder.add_character_slot()
        self.builder.active_characters[-1]["char_combo"].set_value(name)

    def generate(self):
        self.builder._generate_standard_prompt()
        return self.builder.txt_output.toPlainText()

    def add_row(self, scope, prefix, suffix):
        row = self.card.add_wrapper()
        row.combo_scope.setCurrentIndex(row.combo_scope.findData(scope))
        edit(row, prefix, suffix)
        return row

    def test_card_rows_reach_the_prompt_and_edits_are_live(self):
        style = self.add_row("style", "<s>", "</s>")
        self.add_row("character_outfit", "<co>", "</co>")
        self.add_row("scenario", "<sc>", "</sc>")
        self.add_character("Alice")
        self.add_character("Bob")
        self.assertEqual(
            self.generate(),
            "<s>anime style, a scene of 2 characters</s>"
            "\n\nFirst: <co>alice tags</co>."
            "\nSecond: <co>bob tags</co>."
            "\n\n<sc>on a beach</sc>")
        edit(style, "{", "}")
        self.assertEqual(
            self.generate(),
            "{anime style, a scene of 2 characters}"
            "\n\nFirst: <co>alice tags</co>."
            "\nSecond: <co>bob tags</co>."
            "\n\n<sc>on a beach</sc>")

    def test_removing_a_row_restores_the_previous_prompt(self):
        self.builder.combo_scenario.set_value("None")
        row = self.add_row("style", "<s>", "</s>")
        self.add_character("Alice")
        self.assertEqual(self.generate(),
                         "<s>anime style,</s>\n\nalice tags.")
        self.card.remove_row(row)
        self.assertEqual(self.generate(), "anime style,\n\nalice tags.")

    def test_apply_switch_changes_a_single_character_prompt(self):
        self.builder.combo_style.set_value("None")
        self.builder.combo_scenario.set_value("None")
        row = self.add_row("character_outfit", "<co>", "</co>")
        row.combo_apply.setCurrentIndex(
            row.combo_apply.findData(LLM_APPLY_ALWAYS))
        self.add_character("Alice")
        self.assertEqual(self.generate(), "<co>alice tags</co>.")
        row.combo_apply.setCurrentIndex(
            row.combo_apply.findData(LLM_APPLY_MULTIPLE))
        self.assertEqual(self.generate(), "alice tags.")


if __name__ == "__main__":
    unittest.main()
