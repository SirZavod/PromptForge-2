"""Session 56 tests: display-only aliases for canon outfits.

The alias is a label, never a key: it lives in the entry's sidecar JSON
as `display_alias`, is shown in Library and Builder, and never renames
the real `Character_Canon_N` file or reaches prompt text.

Covers:
- `save_library_meta` / `load_library_meta` round-trip, preservation
  when unrelated fields are saved, and explicit clearing with "".
- `list_active_outfit_display_options_for_character` pairs, duplicate
  aliases, shared-name collisions, inactive filtering.
- `AutocompleteCombobox.set_items_with_data` display/value separation,
  including filtering by alias, real "Canon N" and full file name.
- Library list suffix + search + card save-without-rename + uncheck /
  recheck behavior + duplicate clearing the alias.
- Builder outfit selector showing the alias while storing "Canon N".

Run headless with:
    QT_QPA_PLATFORM=offscreen python -m unittest tests.test_outfit_alias_session56 -v
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import tempfile
import unittest
from unittest.mock import patch

from PyQt6.QtWidgets import QApplication, QMessageBox

from backend.constants import CATEGORIES, LIBRARY_FOLDERS_FILE_NAME, THEMES
from backend.file_manager import (
    export_library,
    extract_library_zip,
    init_folders,
    list_active_outfit_display_options_for_character,
    load_library_meta,
    merge_imported_library,
    save_library_meta,
)
from ui.dialogs import themed_message_box
from ui.tabs.builder_tab import BuilderTab
from ui.tabs.library_tab import LibraryTab
from ui.widgets.autocomplete import AutocompleteCombobox

# Keep parentless Qt widgets alive for the whole module run; see the
# same pattern in test_library_tab_session30.py.
_keepalive = []


def _touch(data_dir, cat, name, content="some tags"):
    with open(os.path.join(data_dir, cat, f"{name}.txt"), "w", encoding="utf-8") as f:
        f.write(content)


def _quiet_message_boxes():
    return [
        patch.object(themed_message_box, "information", lambda *a, **k: None),
        patch.object(themed_message_box, "critical", lambda *a, **k: None),
        patch.object(themed_message_box, "warning", lambda *a, **k: None),
        patch.object(themed_message_box, "question",
                     lambda *a, **k: QMessageBox.StandardButton.Yes),
    ]


class TestMetaAlias(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.data_dir = self._tmp.name
        self._work = tempfile.TemporaryDirectory()
        self.work_dir = self._work.name
        init_folders(self.data_dir, CATEGORIES)

    def tearDown(self):
        self._work.cleanup()
        self._tmp.cleanup()

    def test_export_import_carries_alias(self):
        _touch(self.data_dir, "outfits", "Alice_Canon_1")
        save_library_meta(self.data_dir, "outfits", "Alice_Canon_1",
                          display_alias="Office Suit")
        zip_path = os.path.join(self.work_dir, "library.zip")
        export_library(self.data_dir, zip_path)
        extract_dir = os.path.join(self.work_dir, "extract")
        extract_library_zip(zip_path, extract_dir)
        new_data = os.path.join(self.work_dir, "new_data")
        init_folders(new_data, CATEGORIES)
        merge_imported_library(
            new_data, extract_dir, ["outfits"], {},
            os.path.join(new_data, LIBRARY_FOLDERS_FILE_NAME))
        self.assertEqual(
            load_library_meta(new_data, "outfits", "Alice_Canon_1")["display_alias"],
            "Office Suit")

    def test_alias_roundtrip_and_sidecar_lives_alone(self):
        save_library_meta(self.data_dir, "outfits", "Alice_Canon_1",
                          display_alias="Office Suit")
        self.assertEqual(
            load_library_meta(self.data_dir, "outfits", "Alice_Canon_1")["display_alias"],
            "Office Suit")
        self.assertTrue(os.path.exists(os.path.join(
            self.data_dir, "outfits", "Alice_Canon_1.meta.json")))

    def test_unrelated_save_preserves_alias(self):
        save_library_meta(self.data_dir, "outfits", "Alice_Canon_1",
                          display_alias="Office Suit")
        # This is what _persist_current_lib_meta / video / LoRA callers
        # do: save their own fields without mentioning the alias.
        save_library_meta(self.data_dir, "outfits", "Alice_Canon_1",
                          source_url="https://example.test")
        meta = load_library_meta(self.data_dir, "outfits", "Alice_Canon_1")
        self.assertEqual(meta["display_alias"], "Office Suit")
        self.assertEqual(meta["source_url"], "https://example.test")

    def test_explicit_empty_alias_clears_it(self):
        save_library_meta(self.data_dir, "outfits", "Alice_Canon_1",
                          source_url="https://example.test",
                          display_alias="Office Suit")
        save_library_meta(self.data_dir, "outfits", "Alice_Canon_1",
                          source_url="https://example.test",
                          display_alias="")
        self.assertIsNone(
            load_library_meta(self.data_dir, "outfits", "Alice_Canon_1")["display_alias"])

    def test_clearing_last_field_removes_sidecar(self):
        save_library_meta(self.data_dir, "outfits", "Alice_Canon_1",
                          display_alias="Office Suit")
        save_library_meta(self.data_dir, "outfits", "Alice_Canon_1",
                          display_alias="")
        self.assertFalse(os.path.exists(os.path.join(
            self.data_dir, "outfits", "Alice_Canon_1.meta.json")))
        self.assertIsNone(
            load_library_meta(self.data_dir, "outfits", "Alice_Canon_1")["display_alias"])

    def test_legacy_meta_without_alias_loads_none(self):
        save_library_meta(self.data_dir, "outfits", "Alice_Canon_1",
                          source_url="https://example.test")
        self.assertIsNone(
            load_library_meta(self.data_dir, "outfits", "Alice_Canon_1")["display_alias"])


class TestDisplayOptions(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.data_dir = self._tmp.name
        init_folders(self.data_dir, CATEGORIES)
        _touch(self.data_dir, "outfits", "Alice_Canon_1")
        _touch(self.data_dir, "outfits", "Alice_Canon_2")
        _touch(self.data_dir, "outfits", "Casual")

    def tearDown(self):
        self._tmp.cleanup()

    def _options(self, active_map=None):
        return list_active_outfit_display_options_for_character(
            self.data_dir, "Alice", {}, active_map or {})

    def test_alias_becomes_display_real_value_stays_canon_n(self):
        save_library_meta(self.data_dir, "outfits", "Alice_Canon_1",
                          display_alias="Office Suit")
        self.assertEqual(self._options(), [
            ("None", "None"),
            ("Office Suit", "Canon 1"),
            ("Canon 2", "Canon 2"),
            ("Casual", "Casual"),
        ])

    def test_duplicate_aliases_are_disambiguated_with_real_number(self):
        save_library_meta(self.data_dir, "outfits", "Alice_Canon_1",
                          display_alias="Office Suit")
        save_library_meta(self.data_dir, "outfits", "Alice_Canon_2",
                          display_alias="Office Suit")
        self.assertEqual(self._options(), [
            ("None", "None"),
            ("Office Suit (Canon 1)", "Canon 1"),
            ("Office Suit (Canon 2)", "Canon 2"),
            ("Casual", "Casual"),
        ])

    def test_alias_colliding_with_shared_outfit_name_gets_number(self):
        save_library_meta(self.data_dir, "outfits", "Alice_Canon_1",
                          display_alias="Casual")
        self.assertEqual(self._options(), [
            ("None", "None"),
            ("Casual (Canon 1)", "Canon 1"),
            ("Canon 2", "Canon 2"),
            ("Casual", "Casual"),
        ])

    def test_inactive_canon_outfit_is_excluded(self):
        save_library_meta(self.data_dir, "outfits", "Alice_Canon_2",
                          display_alias="Gym")
        options = self._options({"outfits": {"entries": {"Alice_Canon_2"}, "folders": set()}})
        self.assertNotIn("Canon 2", [real for _display, real in options])
        self.assertNotIn("Gym", [display for display, _real in options])

    def test_no_character_returns_only_none(self):
        self.assertEqual(
            list_active_outfit_display_options_for_character(
                self.data_dir, "None", {}, {}),
            [("None", "None")])


class QtTestCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication(sys.argv)

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.data_dir = self._tmp.name
        init_folders(self.data_dir, CATEGORIES)

    def tearDown(self):
        self._tmp.cleanup()


class TestAutocompleteDisplayValue(QtTestCase):
    def setUp(self):
        super().setUp()
        self.combo = AutocompleteCombobox()
        _keepalive.append(self.combo)
        self.combo.set_items_with_data([
            ("Office Suit", "Canon 1", "Office Suit Canon 1 Alice_Canon_1"),
            ("Canon 2", "Canon 2", "Canon 2 Alice_Canon_2"),
        ])

    def tearDown(self):
        self.combo._close_popup()
        super().tearDown()

    def test_set_value_shows_display_and_reads_real_value(self):
        self.combo.set_value("Canon 1")
        self.assertEqual(self.combo.lineEdit().text(), "Office Suit")
        self.assertEqual(self.combo.current_value(), "Canon 1")

    def test_pick_emits_real_value(self):
        picked = []
        self.combo.item_selected.connect(picked.append)
        self.combo._pick("Office Suit")
        self.assertEqual(self.combo.current_value(), "Canon 1")
        self.assertEqual(picked, ["Canon 1"])

    def test_filter_matches_alias(self):
        self.combo._on_text_edited("office")
        self.assertEqual(self.combo._popup_values, ["Office Suit"])

    def test_filter_matches_real_canon_value(self):
        self.combo._on_text_edited("canon 1")
        self.assertEqual(self.combo._popup_values, ["Office Suit"])

    def test_filter_matches_full_real_file_name(self):
        self.combo._on_text_edited("alice_canon_2")
        self.assertEqual(self.combo._popup_values, ["Canon 2"])

    def test_finalize_typed_alias_commits_real_value(self):
        self.combo.lineEdit().setText("office suit")
        self.combo._finalize()
        self.assertEqual(self.combo.current_value(), "Canon 1")
        self.assertEqual(self.combo.lineEdit().text(), "Office Suit")

    def test_plain_set_items_stays_identity(self):
        plain = AutocompleteCombobox()
        _keepalive.append(plain)
        plain.set_items(["Alpha", "Beta"])
        plain.set_value("Alpha")
        self.assertEqual(plain.lineEdit().text(), "Alpha")
        self.assertEqual(plain.current_value(), "Alpha")


class TestLibraryAlias(QtTestCase):
    def setUp(self):
        super().setUp()
        _touch(self.data_dir, "characters", "Alice")
        _touch(self.data_dir, "outfits", "Alice_Canon_1", "office, suit")
        _touch(self.data_dir, "outfits", "Alice_Canon_2", "gym, sport")
        save_library_meta(self.data_dir, "outfits", "Alice_Canon_1",
                          display_alias="Office Suit")
        self._patches = _quiet_message_boxes()
        for p in self._patches:
            p.start()
        self.tab = LibraryTab(
            self.data_dir, THEMES["dark"], {},
            os.path.join(self.data_dir, "_settings.json"))
        _keepalive.append(self.tab)
        self.tab.switch_library_category("outfits")

    def tearDown(self):
        for p in self._patches:
            p.stop()
        super().tearDown()

    def _item_text(self, base):
        item = self.tab._find_entry_item(base)
        self.assertIsNotNone(item, f"entry {base} missing from the tree")
        return item.text(0)

    def test_list_shows_real_name_first_and_alias_suffix(self):
        self.assertEqual(self._item_text("Alice_Canon_1"),
                         "Alice — Canon 1 | Office Suit")
        self.assertEqual(self._item_text("Alice_Canon_2"), "Alice — Canon 2")

    def test_search_matches_alias_and_real_name(self):
        self.tab.ent_search.setText("office")
        self.tab.flush_pending_search()
        self.assertIsNotNone(self.tab._find_entry_item("Alice_Canon_1"))
        self.assertIsNone(self.tab._find_entry_item("Alice_Canon_2"))

        self.tab.ent_search.setText("alice")
        self.tab.flush_pending_search()
        self.assertIsNotNone(self.tab._find_entry_item("Alice_Canon_1"))
        self.assertIsNotNone(self.tab._find_entry_item("Alice_Canon_2"))

        self.tab.ent_search.setText("canon 2")
        self.tab.flush_pending_search()
        self.assertIsNone(self.tab._find_entry_item("Alice_Canon_1"))
        self.assertIsNotNone(self.tab._find_entry_item("Alice_Canon_2"))

    def test_card_loads_alias_and_explains_real_name(self):
        self.tab.on_library_select("Alice_Canon_1")
        self.assertEqual(self.tab.ent_lib_name.text(), "Office Suit")
        self.assertTrue(self.tab.ent_lib_name.isEnabled())
        self.assertEqual(self.tab.lbl_lib_name.text(), "Name (optional):")
        # Session 62: the explanatory hint line was removed.
        self.assertFalse(hasattr(self.tab, "lbl_lib_name_hint"))

    def test_save_alias_does_not_rename_file(self):
        self.tab.on_library_select("Alice_Canon_1")
        self.tab.ent_lib_name.setText("Business Suit")
        self.tab.save_to_library()
        self.assertTrue(os.path.exists(os.path.join(
            self.data_dir, "outfits", "Alice_Canon_1.txt")))
        self.assertFalse(os.path.exists(os.path.join(
            self.data_dir, "outfits", "Business Suit.txt")))
        self.assertEqual(
            load_library_meta(self.data_dir, "outfits", "Alice_Canon_1")["display_alias"],
            "Business Suit")

    def test_uncheck_hides_alias_then_recheck_restores_it(self):
        self.tab.on_library_select("Alice_Canon_1")
        self.tab.chk_canon.setChecked(False)
        self.assertEqual(self.tab.ent_lib_name.text(), "Alice_Canon_1")
        self.assertEqual(self.tab.lbl_lib_name.text(), "Name:")

        self.tab.chk_canon.setChecked(True)
        self.assertEqual(self.tab.ent_lib_name.text(), "Office Suit")
        self.assertEqual(self.tab.lbl_lib_name.text(), "Name (optional):")

    def test_second_save_of_new_canon_edits_same_file(self):
        self.tab.start_new_library_entry(keep_category=True)
        self.tab.chk_canon.setChecked(True)
        self.tab.combo_canon_char.set_items(["Alice"])
        self.tab.combo_canon_char.set_value("Alice")
        self.tab.ent_lib_name.setText("Office Suit")
        self.tab.txt_lib_tags.setPlainText("office, suit")
        self.tab.save_to_library()
        self.assertTrue(os.path.exists(os.path.join(
            self.data_dir, "outfits", "Alice_Canon_3.txt")))

        self.tab.ent_lib_name.setText("Business Suit")
        self.tab.save_to_library()
        self.assertFalse(os.path.exists(os.path.join(
            self.data_dir, "outfits", "Alice_Canon_4.txt")))
        self.assertEqual(
            load_library_meta(self.data_dir, "outfits", "Alice_Canon_3")["display_alias"],
            "Business Suit")

    def test_rename_while_canon_unchecked_moves_alias_and_clears_owner(self):
        self.tab.on_library_select("Alice_Canon_1")
        self.tab.chk_canon.setChecked(False)
        self.tab.ent_lib_name.setText("Office Renamed")
        self.tab.save_to_library()
        self.assertTrue(os.path.exists(os.path.join(
            self.data_dir, "outfits", "Office Renamed.txt")))
        self.assertFalse(os.path.exists(os.path.join(
            self.data_dir, "outfits", "Alice_Canon_1.txt")))
        self.assertIsNone(self.tab.editing_canon_owner)
        self.assertEqual(
            load_library_meta(self.data_dir, "outfits", "Office Renamed")["display_alias"],
            "Office Suit")

    def test_duplicate_alias_only_original_leaves_no_alias_on_copy(self):
        self.tab.on_library_select("Alice_Canon_1")
        self.tab.duplicate_library_entry()
        self.assertIsNone(
            load_library_meta(self.data_dir, "outfits", "Alice_Canon_3")["display_alias"])

    def test_duplicate_copy_does_not_inherit_alias(self):
        # Give Canon 1 another meta field so duplicate's save path runs.
        save_library_meta(self.data_dir, "outfits", "Alice_Canon_1",
                          source_url="https://example.test")
        self.tab.on_library_select("Alice_Canon_1")
        self.tab.duplicate_library_entry()
        copy_meta = load_library_meta(self.data_dir, "outfits", "Alice_Canon_3")
        self.assertIsNone(copy_meta["display_alias"])
        self.assertEqual(copy_meta["source_url"], "https://example.test")
        self.assertEqual(
            load_library_meta(self.data_dir, "outfits", "Alice_Canon_1")["display_alias"],
            "Office Suit")


class TestBuilderAlias(QtTestCase):
    def setUp(self):
        super().setUp()
        _touch(self.data_dir, "characters", "Alice")
        _touch(self.data_dir, "outfits", "Alice_Canon_1")
        _touch(self.data_dir, "outfits", "Alice_Canon_2")
        save_library_meta(self.data_dir, "outfits", "Alice_Canon_1",
                          display_alias="Office Suit")
        self.builder = BuilderTab(
            self.data_dir, THEMES["dark"], {},
            os.path.join(self.data_dir, "_settings.json"))
        _keepalive.append(self.builder)

    def test_combo_items_carry_alias_display_and_real_value(self):
        items = self.builder._outfit_combo_items("Alice")
        self.assertIn(("Office Suit", "Canon 1",
                       "Office Suit Canon 1 Alice_Canon_1",
                       "Alice — Canon 1"), items)
        self.assertIn(("Canon 2", "Canon 2",
                       "Canon 2 Canon 2 Alice_Canon_2",
                       "Alice — Canon 2"), items)

    def test_tooltip_reveals_real_name(self):
        outfit = AutocompleteCombobox()
        _keepalive.append(outfit)
        outfit.set_items_with_data(self.builder._outfit_combo_items("Alice"))
        outfit.set_value("Canon 1")
        self.assertEqual(outfit.lineEdit().toolTip(), "Alice — Canon 1")
        outfit._open_popup(["Office Suit"])
        self.assertEqual(outfit._listbox.item(0).toolTip(), "Alice — Canon 1")
        outfit._close_popup()

    def test_refresh_shows_alias_but_stores_canon_n(self):
        char = AutocompleteCombobox()
        outfit = AutocompleteCombobox()
        _keepalive.extend([char, outfit])
        char.set_items(["None", "Alice"])
        char.set_value("Alice")
        self.builder._refresh_outfit_choices(char, outfit)
        self.assertIn("Canon 1", outfit._all_values)

        outfit.set_value("Canon 1")
        self.assertEqual(outfit.lineEdit().text(), "Office Suit")
        self.assertEqual(outfit.current_value(), "Canon 1")

        # A library refresh must not lose the selection just because
        # the alias is what's visible.
        self.builder._refresh_outfit_choices(char, outfit)
        self.assertEqual(outfit.current_value(), "Canon 1")
        self.assertEqual(outfit.lineEdit().text(), "Office Suit")

    def test_update_outfit_list_resets_to_none(self):
        char = AutocompleteCombobox()
        outfit = AutocompleteCombobox()
        _keepalive.extend([char, outfit])
        char.set_items(["None", "Alice"])
        char.set_value("Alice")
        outfit.set_value("Canon 1")
        self.builder._update_outfit_list(char, outfit)
        self.assertEqual(outfit.current_value(), "None")


if __name__ == "__main__":
    unittest.main()
