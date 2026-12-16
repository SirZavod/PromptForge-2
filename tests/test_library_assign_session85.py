"""Session 85, 85.3 (D68): Assign / Clear LoRA for a multi-entry selection.

The tree shows one category at a time, so "many entries" means several
rows in the current category. The context-menu test captures the built
submenus; the write tests call the handlers directly with the same
entry-name lists the menu passes.

Run:
    python -m pytest tests/test_library_assign_session85.py -q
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

from PyQt6.QtCore import QPoint
from PyQt6.QtWidgets import QApplication, QMenu

from backend.constants import CATEGORIES, THEMES
from backend.file_manager import (
    add_lora_profile,
    get_lora_binding,
    init_folders,
    is_entry_active_for,
    load_active_map_for,
    load_library_meta,
    set_lora_binding,
    set_lora_source,
)
from ui.dialogs import themed_message_box
from ui.dialogs.lora_assign_dialog import LoraAssignDialog
from ui.tabs.library_tab import LibraryTab

LORA = "anima.safetensors"
OTHER_LORA = "other.safetensors"


_SHARED = {}


def setUpModule():
    _SHARED["app"] = QApplication.instance() or QApplication(sys.argv)


def tearDownModule():
    _SHARED.clear()


def _write_entry(data_dir, category, name):
    with open(os.path.join(data_dir, category, f"{name}.txt"),
              "w", encoding="utf-8") as f:
        f.write("tags")


class AssignCase(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(prefix="pf_s85_assign_")
        init_folders(self.d, CATEGORIES)
        for name in ("Alice", "Bob", "Carol"):
            _write_entry(self.d, "characters", name)
        self.info = []
        patcher = patch.object(
            themed_message_box, "information",
            lambda *a, **k: self.info.append(a[2] if len(a) > 2 else ""))
        patcher.start()
        self.addCleanup(patcher.stop)
        self.tab = LibraryTab(self.d, THEMES["dark"], {},
                              os.path.join(self.d, "_settings.json"))
        self.addCleanup(self._drop_tab)
        self.tab.switch_library_category("characters")
        self.tab._update_available_loras([LORA, OTHER_LORA])
        self.profile_a = add_lora_profile(self.d, "Anima")["id"]
        self.tab.reload_lora_profiles()

    def _drop_tab(self):
        self.tab.deleteLater()

    def binding(self, name, owner=None):
        return get_lora_binding(
            load_library_meta(self.d, "characters", name), owner)

    def choose(self, chosen=LORA):
        return patch.object(LoraAssignDialog, "get_selected_lora",
                            return_value=chosen)


class TargetTests(AssignCase):
    def test_default_then_every_own_list_model_once(self):
        shared_default = add_lora_profile(self.d, "Shared")["id"]
        set_lora_source(self.d, shared_default, "default")
        shared_own = add_lora_profile(self.d, "Shared 2")["id"]
        set_lora_source(self.d, shared_own, self.profile_a)
        self.tab.reload_lora_profiles()
        targets = self.tab._bulk_lora_targets()
        self.assertEqual([label for label, _owner in targets], ["Default", "Anima"])
        self.assertIsNone(targets[0][1])
        self.assertEqual(targets[1][1], self.profile_a)

    def test_a_placeholder_model_is_its_own_list(self):
        save = [{"id": "ghost", "name": "Imported model ghost",
                 "incomplete": True}]
        with open(os.path.join(self.d, "_lora_profiles.json"), "w",
                  encoding="utf-8") as f:
            json.dump({"profiles": save}, f)
        self.tab.reload_lora_profiles()
        targets = self.tab._bulk_lora_targets()
        self.assertIn(("Imported model ghost", "ghost"), targets)


class AssignTests(AssignCase):
    def test_assign_default_to_several_entries(self):
        with self.choose():
            self.tab._bulk_assign_lora(["Alice", "Bob", "Carol"], None, "Default")
        for name in ("Alice", "Bob", "Carol"):
            self.assertEqual(self.binding(name), (LORA, 1.0))
        self.assertEqual(self.tab.lbl_lib_status.text(),
                         f'Assigned {LORA} to 3 entries for "Default"')

    def test_existing_strength_is_preserved_others_take_the_spinner(self):
        set_lora_binding(self.d, "characters", "Alice", self.profile_a, OTHER_LORA, 0.6)
        self.tab.spin_lib_lora_strength.setValue(1.4)
        with self.choose():
            self.tab._bulk_assign_lora(["Alice", "Bob"], self.profile_a, "Anima")
        self.assertEqual(self.binding("Alice", self.profile_a), (LORA, 0.6))
        self.assertEqual(self.binding("Bob", self.profile_a), (LORA, 1.4))

    def test_own_list_assignment_wakes_an_auto_entry_once(self):
        with self.choose():
            self.tab._bulk_assign_lora(["Alice"], self.profile_a, "Anima")
        self.assertTrue(is_entry_active_for(
            self.d, self.profile_a, load_active_map_for(self.d, self.profile_a),
            self.tab.folder_maps, "characters", "Alice"))

    def test_cancel_writes_nothing(self):
        before = self.tab.lbl_lib_status.text()
        with self.choose(None):
            self.tab._bulk_assign_lora(["Alice", "Bob"], None, "Default")
        self.assertEqual(self.binding("Alice"), (None, 1.0))
        self.assertEqual(self.binding("Bob"), (None, 1.0))
        self.assertEqual(self.tab.lbl_lib_status.text(), before)

    def test_no_available_loras_explains_and_writes_nothing(self):
        self.tab._update_available_loras([])
        with self.choose():
            self.tab._bulk_assign_lora(["Alice"], None, "Default")
        self.assertTrue(self.info)
        self.assertEqual(self.binding("Alice"), (None, 1.0))


class ClearTests(AssignCase):
    def test_clear_counts_written_and_skipped_entries(self):
        set_lora_binding(self.d, "characters", "Alice", None, LORA, 1.0)
        set_lora_binding(self.d, "characters", "Bob", None, LORA, 0.8)
        self.tab._bulk_clear_lora(["Alice", "Bob", "Carol"], None, "Default")
        self.assertEqual(self.binding("Alice"), (None, 1.0))
        self.assertEqual(self.binding("Bob"), (None, 1.0))
        self.assertEqual(self.tab.lbl_lib_status.text(),
                         'Cleared LoRA on 2 entries for "Default"; 1 skipped')

    def test_clear_only_touches_the_chosen_list(self):
        set_lora_binding(self.d, "characters", "Alice", None, LORA, 1.0)
        set_lora_binding(self.d, "characters", "Alice", self.profile_a, OTHER_LORA, 1.0)
        self.tab._bulk_clear_lora(["Alice"], self.profile_a, "Anima")
        self.assertEqual(self.binding("Alice"), (LORA, 1.0))
        self.assertEqual(self.binding("Alice", self.profile_a), (None, 1.0))


class MenuTests(AssignCase):
    def test_the_menu_offers_assign_and_clear_per_list(self):
        add_lora_profile(self.d, "Bocchi")
        self.tab.reload_lora_profiles()
        self.tab._find_entry_item("Alice").setSelected(True)
        self.tab._find_entry_item("Bob").setSelected(True)
        captured = {}

        def fake_exec(menu, *_args, **_kwargs):
            for action in menu.actions():
                submenu = action.menu()
                if submenu is not None:
                    captured[action.text()] = [
                        sub.text() for sub in submenu.actions()]
            return None

        with patch.object(QMenu, "exec", fake_exec):
            self.tab._on_tree_context_menu(QPoint(-10, -10))
        self.assertEqual(captured.get("Assign LoRA… (2 entries)"),
                         ["Default", "Anima", "Bocchi"])
        self.assertEqual(captured.get("Clear LoRA… (2 entries)"),
                         ["Default", "Anima", "Bocchi"])

    def test_a_submenu_action_writes_through_the_bulk_path(self):
        captured = {}

        def fake_exec(menu, *_args, **_kwargs):
            for action in menu.actions():
                submenu = action.menu()
                if submenu is not None:
                    captured[action.text()] = submenu
            return None

        self.tab._find_entry_item("Alice").setSelected(True)
        with patch.object(QMenu, "exec", fake_exec), self.choose():
            self.tab._on_tree_context_menu(QPoint(-10, -10))
            for action in captured["Assign LoRA…"].actions():
                if action.text() == "Default":
                    action.trigger()
        self.assertEqual(self.binding("Alice"), (LORA, 1.0))


if __name__ == "__main__":
    unittest.main()
