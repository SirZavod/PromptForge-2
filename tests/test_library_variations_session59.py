"""Session 59 tests: Library UI for character variations.

Backend rules live in Session 58 (`test_character_variations_session58`);
this module checks that the Library tab exposes them correctly:
nested rows under the parent, the Variations card, the Add flow, the
Name field acting as the variation LABEL, cascades on rename/delete,
and the drag / context-menu rules.

Run headless with:
    QT_QPA_PLATFORM=offscreen python -m unittest tests.test_library_variations_session59 -v
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import tempfile
import unittest
from unittest.mock import patch

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QApplication, QMessageBox

from backend.constants import CATEGORIES, THEMES
from backend.file_manager import (
    create_character_variation,
    get_character_parent_list,
    init_folders,
    load_library_meta,
    read_file_content,
    save_library_meta,
    set_entry_folder,
    variation_parent,
)
from ui.dialogs import themed_message_box
from ui.tabs.library_tab import LibraryTab, _KIND_ENTRY

_keepalive = []
YES = QMessageBox.StandardButton.Yes
NO = QMessageBox.StandardButton.No


def _touch(data_dir, cat, name, content="some tags"):
    with open(os.path.join(data_dir, cat, f"{name}.txt"), "w", encoding="utf-8") as f:
        f.write(content)


class LibraryVariationCase(unittest.TestCase):
    answer = YES

    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication(sys.argv)

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.data_dir = self._tmp.name
        init_folders(self.data_dir, CATEGORIES)
        _touch(self.data_dir, "characters", "Alice", "1girl, alice, red hair")
        _touch(self.data_dir, "characters", "Bob", "1boy, bob")
        self.questions = []

        def _question(*a, **k):
            self.questions.append(a[2] if len(a) > 2 else "")
            return self.answer

        self._patches = [
            patch.object(themed_message_box, "information", lambda *a, **k: None),
            patch.object(themed_message_box, "critical", lambda *a, **k: None),
            patch.object(themed_message_box, "warning", lambda *a, **k: None),
            patch.object(themed_message_box, "question", _question),
        ]
        for p in self._patches:
            p.start()
        self.tab = LibraryTab(self.data_dir, THEMES["dark"], {},
                              os.path.join(self.data_dir, "_settings.json"))
        _keepalive.append(self.tab)
        self.tab.switch_library_category("characters")

    def tearDown(self):
        for p in self._patches:
            p.stop()
        self._tmp.cleanup()

    # helpers ---------------------------------------------------------
    def make_variation(self, parent="Alice", label=None):
        name = create_character_variation(
            self.data_dir, parent, self.tab.folder_maps, self.tab.folders_file,
            self.tab.active_map, self.tab.active_file, label=label)
        self.tab.refresh_library_list()
        return name

    def top_level_texts(self):
        tree = self.tab.tree_library
        return [tree.topLevelItem(i).text(0) for i in range(tree.topLevelItemCount())]

    def select(self, base):
        self.assertTrue(self.tab._select_entry_by_base(base), f"{base} not in tree")

    def visible(self, widget):
        return widget.isVisibleTo(self.tab)


class TestNestedRows(LibraryVariationCase):
    def test_variation_is_a_child_row_not_a_top_level_entry(self):
        v = self.make_variation(label="fox-human")
        self.assertEqual(self.top_level_texts(), ["Alice", "Bob"])
        parent_item = self.tab._find_entry_item("Alice")
        self.assertEqual(parent_item.childCount(), 1)
        child = parent_item.child(0)
        self.assertEqual(child.text(0), "fox-human")
        data = child.data(0, Qt.ItemDataRole.UserRole)
        self.assertEqual(data["base"], v)
        self.assertEqual(data["variation_of"], "Alice")
        self.assertEqual(data["kind"], _KIND_ENTRY)

    def test_child_is_selectable_but_not_draggable_parent_is(self):
        self.make_variation()
        parent_item = self.tab._find_entry_item("Alice")
        child = parent_item.child(0)
        self.assertTrue(child.flags() & Qt.ItemFlag.ItemIsSelectable)
        self.assertFalse(child.flags() & Qt.ItemFlag.ItemIsDragEnabled)
        self.assertTrue(parent_item.flags() & Qt.ItemFlag.ItemIsDragEnabled)

    def test_count_includes_variations(self):
        self.make_variation()
        self.make_variation()
        self.assertEqual(self.tab.lbl_lib_count.text(), "4 entries")

    def test_parent_collapsed_by_default_and_expand_state_survives_refresh(self):
        self.make_variation()
        item = self.tab._find_entry_item("Alice")
        self.assertFalse(item.isExpanded())
        item.setExpanded(True)
        self.assertIn("Alice", self.tab.expanded_parents)
        self.tab.refresh_library_list()
        self.assertTrue(self.tab._find_entry_item("Alice").isExpanded())
        self.tab._find_entry_item("Alice").setExpanded(False)
        self.assertNotIn("Alice", self.tab.expanded_parents)

    def test_duplicate_labels_are_disambiguated_with_stable_suffix(self):
        a = self.make_variation(label="human")
        b = self.make_variation(label="human")
        parent_item = self.tab._find_entry_item("Alice")
        texts = sorted(parent_item.child(i).text(0) for i in range(parent_item.childCount()))
        self.assertEqual(texts, ["human (V1)", "human (V2)"])
        self.assertNotEqual(a, b)

    def test_inactive_variation_is_dimmed_and_sorted_last(self):
        a = self.make_variation(label="alpha")
        self.make_variation(label="beta")
        self.tab._set_active_and_refresh([a], [], False)
        item = self.tab._find_entry_item("Alice")
        item.setExpanded(True)
        self.assertEqual([item.child(i).text(0) for i in range(2)], ["beta", "alpha"])

    def test_orphan_variation_stays_a_normal_top_level_entry(self):
        v = self.make_variation()
        os.remove(os.path.join(self.data_dir, "characters", "Alice.txt"))
        self.tab.refresh_library_list()
        self.assertIn(v, self.top_level_texts())

    def test_variation_follows_parent_into_its_folder_in_the_tree(self):
        set_entry_folder(self.tab.folder_maps, self.tab.folders_file,
                         "characters", "Alice", "Cast")
        v = self.make_variation()
        self.tab.expanded_folders.setdefault("characters", set()).add("Cast")
        self.tab.refresh_library_list()
        parent_item = self.tab._find_entry_item("Alice")
        self.assertEqual(parent_item.childCount(), 1)
        self.assertEqual(parent_item.parent().text(0).strip("📁 ").strip(), "Cast")
        self.assertIsNotNone(self.tab._find_entry_item(v))

    def test_other_categories_are_untouched(self):
        self.make_variation()
        _touch(self.data_dir, "styles", "Noir", "noir")
        self.tab.switch_library_category("styles")
        self.assertEqual(self.top_level_texts(), ["Noir"])


class TestSearch(LibraryVariationCase):
    def test_search_by_variation_label_keeps_parent_context(self):
        self.make_variation(label="fox-human")
        self.make_variation(label="plain")
        self.tab.ent_search.setText("fox")
        self.tab.flush_pending_search()
        self.assertEqual(self.top_level_texts(), ["Alice"])
        item = self.tab._find_entry_item("Alice")
        self.assertEqual([item.child(i).text(0) for i in range(item.childCount())], ["fox-human"])
        self.assertTrue(item.isExpanded())
        self.assertEqual(self.tab.lbl_lib_count.text(), "2 entries")

    def test_search_matching_parent_shows_all_its_variations(self):
        self.make_variation(label="fox-human")
        self.make_variation(label="plain")
        self.tab.ent_search.setText("alice")
        self.tab.flush_pending_search()
        item = self.tab._find_entry_item("Alice")
        self.assertEqual(item.childCount(), 2)

    def test_search_matches_variation_text_content(self):
        v = self.make_variation(label="x")
        with open(os.path.join(self.data_dir, "characters", f"{v}.txt"), "w", encoding="utf-8") as f:
            f.write("fox ears, tail")
        self.tab.ent_search.setText("fox ears")
        self.tab.flush_pending_search()
        self.assertEqual(self.top_level_texts(), ["Alice"])

    def test_search_does_not_pollute_remembered_expand_state(self):
        self.make_variation(label="fox-human")
        self.tab.ent_search.setText("fox")
        self.tab.flush_pending_search()
        self.assertNotIn("Alice", self.tab.expanded_parents)


class TestVariationsCard(LibraryVariationCase):
    def test_card_hidden_for_new_entry_and_other_categories(self):
        self.assertFalse(self.visible(self.tab.frame_variations))
        self.select("Alice")
        self.assertTrue(self.visible(self.tab.frame_variations))
        self.tab.switch_library_category("styles")
        self.assertFalse(self.visible(self.tab.frame_variations))

    def test_parent_card_shows_add_and_variation_list(self):
        self.select("Alice")
        self.assertTrue(self.visible(self.tab.btn_add_variation))
        self.assertFalse(self.visible(self.tab.btn_go_parent))
        self.assertFalse(self.visible(self.tab.list_variations))
        self.assertIn("No variations", self.tab.lbl_variation_info.text())
        self.make_variation(label="fox-human")
        self.select("Alice")
        self.assertTrue(self.visible(self.tab.list_variations))
        self.assertEqual(self.tab.list_variations.count(), 1)
        self.assertEqual(self.tab.list_variations.item(0).text(), "fox-human")
        self.assertIn("1 variation.", self.tab.lbl_variation_info.text())

    def test_variation_card_shows_parent_link_and_label_field(self):
        v = self.make_variation(label="fox-human")
        self.select(v)
        self.assertEqual(self.tab.editing_variation_parent, "Alice")
        self.assertFalse(self.visible(self.tab.btn_add_variation))
        self.assertTrue(self.visible(self.tab.btn_go_parent))
        self.assertIn("Alice", self.tab.lbl_variation_info.text())
        self.assertEqual(self.tab.lbl_lib_name.text(), "Label:")
        self.assertEqual(self.tab.ent_lib_name.text(), "fox-human")
        # Session 62: no explanatory hint line any more.
        self.assertFalse(hasattr(self.tab, "lbl_lib_name_hint"))

    def test_selecting_parent_afterwards_restores_normal_name_field(self):
        v = self.make_variation(label="fox-human")
        self.select(v)
        self.select("Alice")
        self.assertIsNone(self.tab.editing_variation_parent)
        self.assertEqual(self.tab.lbl_lib_name.text(), "Name:")
        self.assertEqual(self.tab.ent_lib_name.text(), "Alice")

    def test_go_to_parent_button_selects_parent(self):
        v = self.make_variation()
        self.select(v)
        self.tab.btn_go_parent.click()
        self.assertEqual(self.tab.selected_file, "Alice")

    def test_activating_a_list_row_selects_that_variation(self):
        v = self.make_variation(label="fox-human")
        self.select("Alice")
        self.tab._on_variation_list_activated(self.tab.list_variations.item(0))
        self.assertEqual(self.tab.selected_file, v)

    def test_new_entry_resets_variation_state(self):
        v = self.make_variation()
        self.select(v)
        self.tab.start_new_library_entry(keep_category=True)
        self.assertIsNone(self.tab.editing_variation_parent)
        self.assertEqual(self.tab.lbl_lib_name.text(), "Name:")
        self.assertFalse(self.visible(self.tab.frame_variations))


class TestAddFlow(LibraryVariationCase):
    def test_add_creates_a_copy_selects_it_and_mentions_copy_not_delta(self):
        self.select("Alice")
        self.tab.add_character_variation()
        self.assertEqual(self.tab.selected_file, "Alice__V1")
        self.assertEqual(self.tab.editing_variation_parent, "Alice")
        self.assertEqual(read_file_content(self.data_dir, "characters", "Alice__V1"),
                         "1girl, alice, red hair")
        self.assertEqual(self.tab.ent_lib_name.text(), "Variation 1")
        self.assertTrue(self.tab._find_entry_item("Alice").isExpanded())
        self.assertTrue(any("will not update" in q for q in self.questions))

    def test_add_declined_creates_nothing(self):
        self.answer = NO
        self.select("Alice")
        self.tab.add_character_variation()
        self.assertFalse(os.path.exists(os.path.join(self.data_dir, "characters", "Alice__V1.txt")))
        self.assertEqual(self.tab.selected_file, "Alice")

    def test_add_is_refused_on_a_variation_card(self):
        v = self.make_variation()
        self.select(v)
        self.tab.add_character_variation()
        self.assertFalse(os.path.exists(os.path.join(self.data_dir, "characters", f"{v}__V1.txt")))

    def test_add_snapshots_saved_text_and_warns_about_unsaved_edits(self):
        self.select("Alice")
        self.tab.txt_lib_tags.setPlainText("edited but unsaved")
        self.tab.add_character_variation()
        self.assertEqual(read_file_content(self.data_dir, "characters", "Alice__V1"),
                         "1girl, alice, red hair")
        self.assertTrue(any("Unsaved changes" in q for q in self.questions))

    def test_add_emits_library_changed(self):
        seen = []
        self.tab.library_changed.connect(lambda: seen.append(1))
        self.select("Alice")
        self.tab.add_character_variation()
        self.assertTrue(seen)

    def test_add_inherits_parent_folder_in_tree(self):
        set_entry_folder(self.tab.folder_maps, self.tab.folders_file,
                         "characters", "Alice", "Cast")
        self.tab.expanded_folders.setdefault("characters", set()).add("Cast")
        self.tab.refresh_library_list()
        self.select("Alice")
        self.tab.add_character_variation()
        self.assertEqual(self.tab.folder_maps["characters"]["Alice__V1"], "Cast")


class TestSaveLabel(LibraryVariationCase):
    def test_save_changes_label_not_file_name(self):
        v = self.make_variation(label="old")
        self.select(v)
        self.tab.ent_lib_name.setText("fox-human")
        self.tab.txt_lib_tags.setPlainText("1girl, fox ears")
        self.tab.save_to_library()
        self.assertEqual(load_library_meta(self.data_dir, "characters", v)["variation_label"],
                         "fox-human")
        self.assertEqual(variation_parent(self.data_dir, v), "Alice")
        self.assertTrue(os.path.exists(os.path.join(self.data_dir, "characters", f"{v}.txt")))
        self.assertEqual(read_file_content(self.data_dir, "characters", v), "1girl, fox ears")
        self.assertEqual(self.tab.selected_file, v)
        self.assertEqual(self.tab._find_entry_item(v).text(0), "fox-human")

    def test_empty_label_is_rejected_and_nothing_changes(self):
        v = self.make_variation(label="keep")
        self.select(v)
        self.tab.ent_lib_name.setText("   ")
        self.tab.save_to_library()
        self.assertEqual(load_library_meta(self.data_dir, "characters", v)["variation_label"], "keep")

    def test_label_may_contain_characters_not_allowed_in_file_names(self):
        v = self.make_variation()
        self.select(v)
        self.tab.ent_lib_name.setText('fox/human: "v2"')
        self.tab.save_to_library()
        self.assertEqual(load_library_meta(self.data_dir, "characters", v)["variation_label"],
                         'fox/human: "v2"')
        self.assertFalse(self.questions, "no 'invalid characters' prompt for a label")

    def test_save_keeps_lora_binding_and_link(self):
        v = self.make_variation(label="x")
        save_library_meta(self.data_dir, "characters", v, lora="a.safetensors", lora_strength=0.7)
        self.select(v)
        self.tab.save_to_library()
        meta = load_library_meta(self.data_dir, "characters", v)
        self.assertEqual(meta["lora"], "a.safetensors")
        self.assertEqual(meta["variation_of"], "Alice")

    def test_saving_the_parent_does_not_touch_variations(self):
        v = self.make_variation()
        before = read_file_content(self.data_dir, "characters", v)
        self.select("Alice")
        self.tab.txt_lib_tags.setPlainText("changed parent")
        self.tab.save_to_library()
        self.assertEqual(read_file_content(self.data_dir, "characters", v), before)


class TestParentRenameCascade(LibraryVariationCase):
    def setUp(self):
        super().setUp()
        _touch(self.data_dir, "outfits", "Alice_Canon_1", "office suit")
        save_library_meta(self.data_dir, "outfits", "Alice_Canon_1", display_alias="Office")
        self.v = self.make_variation(label="fox-human")

    def test_rename_moves_variations_and_canon_outfits_after_confirmation(self):
        self.select("Alice")
        self.tab.ent_lib_name.setText("Alicia")
        self.tab.save_to_library()
        chars = os.path.join(self.data_dir, "characters")
        self.assertTrue(os.path.exists(os.path.join(chars, "Alicia.txt")))
        self.assertFalse(os.path.exists(os.path.join(chars, "Alice.txt")))
        self.assertTrue(os.path.exists(os.path.join(chars, "Alicia__V1.txt")))
        self.assertEqual(variation_parent(self.data_dir, "Alicia__V1"), "Alicia")
        self.assertEqual(load_library_meta(self.data_dir, "characters", "Alicia__V1")["variation_label"],
                         "fox-human")
        self.assertTrue(os.path.exists(os.path.join(self.data_dir, "outfits", "Alicia_Canon_1.txt")))
        self.assertEqual(load_library_meta(self.data_dir, "outfits", "Alicia_Canon_1")["display_alias"],
                         "Office")
        self.assertTrue(any("1 canon outfit(s) and 1 variation(s)" in q for q in self.questions))
        self.assertEqual(self.tab.selected_file, "Alicia")
        self.assertEqual(self.tab._find_entry_item("Alicia").childCount(), 1)

    def test_rename_declined_changes_nothing(self):
        self.answer = NO
        self.select("Alice")
        self.tab.ent_lib_name.setText("Alicia")
        self.tab.save_to_library()
        chars = os.path.join(self.data_dir, "characters")
        self.assertTrue(os.path.exists(os.path.join(chars, "Alice.txt")))
        self.assertTrue(os.path.exists(os.path.join(chars, "Alice__V1.txt")))
        self.assertFalse(os.path.exists(os.path.join(chars, "Alicia.txt")))

    def test_rename_character_without_dependents_asks_nothing(self):
        self.select("Bob")
        self.tab.ent_lib_name.setText("Robert")
        self.tab.save_to_library()
        self.assertFalse(self.questions)
        self.assertEqual(read_file_content(self.data_dir, "characters", "Robert"), "1boy, bob")
        self.assertFalse(os.path.exists(os.path.join(self.data_dir, "characters", "Bob.txt")))

    def test_rename_onto_existing_character_is_refused(self):
        self.select("Alice")
        self.tab.ent_lib_name.setText("Bob")
        self.tab.save_to_library()
        self.assertTrue(os.path.exists(os.path.join(self.data_dir, "characters", "Alice.txt")))
        self.assertEqual(read_file_content(self.data_dir, "characters", "Bob"), "1boy, bob")

    def test_rename_keeps_folder_and_image_of_the_parent(self):
        set_entry_folder(self.tab.folder_maps, self.tab.folders_file, "characters", "Alice", "Cast")
        from backend.file_manager import library_image_path
        from PIL import Image
        Image.new("RGB", (4, 4), "red").save(
            library_image_path(self.data_dir, "characters", "Alice"), "JPEG")
        self.select("Alice")
        self.tab.ent_lib_name.setText("Alicia")
        self.tab.save_to_library()
        self.assertEqual(self.tab.folder_maps["characters"].get("Alicia"), "Cast")
        self.assertTrue(os.path.exists(library_image_path(self.data_dir, "characters", "Alicia")))
        self.assertFalse(os.path.exists(library_image_path(self.data_dir, "characters", "Alice")))


class TestDuplicate(LibraryVariationCase):
    def test_duplicating_a_variation_stays_a_variation_with_copy_label(self):
        v = self.make_variation(label="fox")
        self.select(v)
        self.tab.duplicate_library_entry()
        new = self.tab.selected_file
        self.assertNotEqual(new, v)
        self.assertEqual(variation_parent(self.data_dir, new), "Alice")
        self.assertEqual(load_library_meta(self.data_dir, "characters", new)["variation_label"],
                         "fox copy")
        self.assertEqual(self.tab.editing_variation_parent, "Alice")

    def test_duplicating_a_parent_does_not_copy_its_variations(self):
        self.make_variation()
        self.select("Alice")
        self.tab.duplicate_library_entry()
        copy = self.tab.selected_file
        self.assertIsNone(variation_parent(self.data_dir, copy))
        self.assertEqual(self.tab._find_entry_item(copy).childCount(), 0)
        self.assertEqual(self.tab._find_entry_item("Alice").childCount(), 1)


class TestDelete(LibraryVariationCase):
    def setUp(self):
        super().setUp()
        _touch(self.data_dir, "outfits", "Alice_Canon_1", "office suit")
        self.v1 = self.make_variation(label="a")
        self.v2 = self.make_variation(label="b")

    def test_deleting_a_parent_cascades_with_counts_in_the_prompt(self):
        self.select("Alice")
        self.tab.delete_library_entry()
        self.assertTrue(any("1 canon outfit(s) and 2 variation(s)" in q for q in self.questions))
        for cat, name in (("characters", "Alice"), ("characters", self.v1),
                          ("characters", self.v2), ("outfits", "Alice_Canon_1")):
            self.assertFalse(os.path.exists(os.path.join(self.data_dir, cat, f"{name}.txt")), name)
        self.assertEqual(self.top_level_texts(), ["Bob"])

    def test_declining_the_cascade_deletes_nothing(self):
        self.answer = NO
        self.select("Alice")
        self.tab.delete_library_entry()
        self.assertTrue(os.path.exists(os.path.join(self.data_dir, "characters", f"{self.v1}.txt")))
        self.assertTrue(os.path.exists(os.path.join(self.data_dir, "characters", "Alice.txt")))

    def test_deleting_a_variation_touches_only_itself(self):
        self.select(self.v1)
        self.tab.delete_library_entry()
        self.assertFalse(os.path.exists(os.path.join(self.data_dir, "characters", f"{self.v1}.txt")))
        for keep in ("Alice", self.v2):
            self.assertTrue(os.path.exists(os.path.join(self.data_dir, "characters", f"{keep}.txt")))
        self.assertTrue(os.path.exists(os.path.join(self.data_dir, "outfits", "Alice_Canon_1.txt")))
        self.assertEqual(self.tab._find_entry_item("Alice").childCount(), 1)

    def test_character_without_dependents_still_deletes_without_a_prompt(self):
        self.select("Bob")
        self.tab.delete_library_entry()
        self.assertFalse(self.questions)
        self.assertFalse(os.path.exists(os.path.join(self.data_dir, "characters", "Bob.txt")))

    def test_canon_only_character_keeps_the_original_wording(self):
        _touch(self.data_dir, "characters", "Cara")
        _touch(self.data_dir, "outfits", "Cara_Canon_1", "x")
        self.tab.refresh_library_list()
        self.select("Cara")
        self.tab.delete_library_entry()
        self.assertTrue(any("has 1 canon outfit(s)" in q and "variation" not in q
                            for q in self.questions))


class TestMoveAndDrag(LibraryVariationCase):
    def test_moving_a_parent_carries_its_variations(self):
        v = self.make_variation()
        self.tab._move_selected_entries_to("Cast", ["Alice"])
        self.assertEqual(self.tab.folder_maps["characters"]["Alice"], "Cast")
        self.assertEqual(self.tab.folder_maps["characters"][v], "Cast")
        self.assertEqual(self.tab._find_entry_item("Alice").childCount(), 1)

    def test_variation_alone_cannot_be_moved(self):
        v = self.make_variation()
        self.tab._move_selected_entries_to("Cast", [v])
        self.assertNotIn(v, self.tab.folder_maps.get("characters", {}))
        self.assertIn("together with their parent", self.tab.lbl_lib_status.text())

    def test_mixed_selection_moves_only_the_parents(self):
        v = self.make_variation()
        self.tab._move_selected_entries_to("Cast", ["Bob", v])
        self.assertEqual(self.tab.folder_maps["characters"]["Bob"], "Cast")
        self.assertNotIn(v, self.tab.folder_maps.get("characters", {}))

    def test_parent_and_its_variation_selected_together_moves_once(self):
        v = self.make_variation()
        self.tab._move_selected_entries_to("Cast", ["Alice", v])
        self.assertEqual(self.tab.folder_maps["characters"]["Alice"], "Cast")
        self.assertEqual(self.tab.folder_maps["characters"][v], "Cast")


class TestCanonPicker(LibraryVariationCase):
    def test_canon_character_picker_lists_parents_only(self):
        self.make_variation()
        self.tab.switch_library_category("outfits")
        self.assertEqual(get_character_parent_list(self.data_dir), ["Alice", "Bob"])
        shown = list(self.tab.combo_canon_char._all_values)
        self.assertIn("Alice", shown)
        self.assertNotIn("Alice__V1", shown)


if __name__ == "__main__":
    unittest.main()
