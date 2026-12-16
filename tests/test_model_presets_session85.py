"""Session 85 — Models and Library QoL.

This module starts with the D70 Active override (backend only); the
UI-side checks for the offline card, the cap and the filter are added
further down as those parts land.

Run:
    python -m pytest tests/test_model_presets_session85.py -q
"""
import json
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from backend.constants import (
    ACTIVE_ENTRY_ACTIVE,
    ACTIVE_ENTRY_INACTIVE,
    CATEGORIES,
)
from backend.file_manager import (
    add_lora_profile,
    init_folders,
    is_entry_active,
    is_entry_active_for,
    load_active_map,
    load_active_map_for,
    owner_active_map_path,
    remove_entry_active_entry,
    rename_entry_active_entry,
    save_active_map_for,
    set_entries_active,
    set_entries_active_for,
    set_folders_active,
    set_folders_active_for,
    set_lora_binding,
)

FOLDER = "Group"


def write_entry(data_dir, category, name):
    folder = os.path.join(data_dir, category)
    os.makedirs(folder, exist_ok=True)
    with open(os.path.join(folder, f"{name}.txt"), "w", encoding="utf-8") as f:
        f.write("tags")


class Case(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(prefix="pf_s85_")
        init_folders(self.d, CATEGORIES)
        self.addCleanup(shutil.rmtree, self.d, ignore_errors=True)
        self.active_file = owner_active_map_path(self.d, None)
        self.folder_maps = {"characters": {}}

    def entry(self, name, folder=""):
        write_entry(self.d, "characters", name)
        if folder:
            self.folder_maps["characters"][name] = folder

    def active_map(self):
        return load_active_map(self.active_file)


class DefaultActiveOverrideTests(Case):
    def test_entry_active_inside_inactive_folder_stays_active(self):
        self.entry("Bob", FOLDER)
        active = self.active_map()
        set_folders_active(active, self.active_file, "characters", [FOLDER], False)
        set_entries_active(active, self.active_file, "characters", ["Bob"], True)
        active = self.active_map()
        self.assertTrue(is_entry_active(active, self.folder_maps,
                                        "characters", "Bob"))
        self.assertIn("Bob", active["characters"]["active_entries"])

    def test_folder_mark_inactive_again_preserves_the_override(self):
        self.entry("Bob", FOLDER)
        active = self.active_map()
        set_entries_active(active, self.active_file, "characters", ["Bob"], True)
        active = self.active_map()
        set_folders_active(active, self.active_file, "characters", [FOLDER], False)
        active = self.active_map()
        set_folders_active(active, self.active_file, "characters", [FOLDER], False)
        active = self.active_map()
        self.assertTrue(is_entry_active(active, self.folder_maps,
                                        "characters", "Bob"))

    def test_folder_mark_active_does_not_wake_an_explicit_inactive_entry(self):
        self.entry("Bob", FOLDER)
        active = self.active_map()
        set_folders_active(active, self.active_file, "characters", [FOLDER], False)
        set_entries_active(active, self.active_file, "characters", ["Bob"], False)
        active = self.active_map()
        set_folders_active(active, self.active_file, "characters", [FOLDER], True)
        active = self.active_map()
        self.assertFalse(is_entry_active(active, self.folder_maps,
                                         "characters", "Bob"))

    def test_explicit_inactive_wins_over_explicit_active(self):
        self.entry("Bob", FOLDER)
        active = self.active_map()
        set_entries_active(active, self.active_file, "characters", ["Bob"], True)
        active = self.active_map()
        active["characters"]["entries"].add("Bob")
        save_active_map_for(self.d, None, active)
        active = self.active_map()
        self.assertFalse(is_entry_active(active, self.folder_maps,
                                         "characters", "Bob"))

    def test_rename_and_delete_carry_the_override(self):
        self.entry("Bob", FOLDER)
        active = self.active_map()
        set_entries_active(active, self.active_file, "characters", ["Bob"], True)
        active = self.active_map()
        rename_entry_active_entry(active, self.active_file, "characters",
                                  "Bob", "Robert")
        active = self.active_map()
        self.assertIn("Robert", active["characters"]["active_entries"])
        self.assertNotIn("Bob", active["characters"]["active_entries"])
        remove_entry_active_entry(active, self.active_file, "characters", "Robert")
        active = self.active_map()
        self.assertEqual(
            active.get("characters", {}).get("active_entries", set()), set())

    def test_old_two_key_file_loads_without_the_override(self):
        with open(self.active_file, "w", encoding="utf-8") as f:
            json.dump({"characters": {"entries": ["Bob"], "folders": []}}, f)
        active = load_active_map(self.active_file)
        self.assertEqual(active["characters"]["active_entries"], set())
        self.assertFalse(is_entry_active(active, self.folder_maps,
                                         "characters", "Bob"))

    def test_empty_override_file_stays_empty(self):
        self.entry("Bob")
        active = self.active_map()
        set_entries_active(active, self.active_file, "characters", ["Bob"], True)
        active = self.active_map()
        set_entries_active(active, self.active_file, "characters", ["Bob"], False)
        active = self.active_map()
        self.assertIn("Bob", active["characters"]["entries"])
        self.assertEqual(active["characters"]["active_entries"], set())


class OwnListActiveOverrideTests(Case):
    def setUp(self):
        super().setUp()
        self.owner = add_lora_profile(self.d, "Orihime")["id"]

    def test_explicit_active_beats_an_inactive_folder(self):
        self.entry("Bob", FOLDER)
        set_folders_active_for(self.d, self.owner, "characters", [FOLDER], False)
        set_entries_active_for(self.d, self.owner, "characters", ["Bob"], True)
        active = load_active_map_for(self.d, self.owner)
        self.assertTrue(is_entry_active_for(
            self.d, self.owner, active, self.folder_maps, "characters", "Bob"))

    def test_explicit_inactive_beats_an_active_folder(self):
        self.entry("Bob", FOLDER)
        set_entries_active_for(self.d, self.owner, "characters", ["Bob"], False)
        active = load_active_map_for(self.d, self.owner)
        self.assertFalse(is_entry_active_for(
            self.d, self.owner, active, self.folder_maps, "characters", "Bob"))

    def test_marking_the_folder_inactive_again_keeps_the_state(self):
        self.entry("Bob", FOLDER)
        set_entries_active_for(self.d, self.owner, "characters", ["Bob"], True)
        set_folders_active_for(self.d, self.owner, "characters", [FOLDER], False)
        set_folders_active_for(self.d, self.owner, "characters", [FOLDER], False)
        active = load_active_map_for(self.d, self.owner)
        self.assertEqual(active["characters"]["entries"]["Bob"],
                         ACTIVE_ENTRY_ACTIVE)
        self.assertTrue(is_entry_active_for(
            self.d, self.owner, active, self.folder_maps, "characters", "Bob"))

    def test_auto_rule_still_applies_without_an_explicit_state(self):
        self.entry("Bob")
        default_owner = None
        set_lora_binding(self.d, "characters", "Bob", default_owner,
                         "Other.safetensors", 1.0)
        set_lora_binding(self.d, "characters", "Bob", self.owner,
                         "Own.safetensors", 1.0)
        active = load_active_map_for(self.d, self.owner)
        self.assertTrue(is_entry_active_for(
            self.d, self.owner, active, self.folder_maps, "characters", "Bob"))
        active.setdefault("characters", {"entries": {}, "folders": set()})
        active["characters"].setdefault("entries", {})["Bob"] = \
            ACTIVE_ENTRY_INACTIVE
        self.assertFalse(is_entry_active_for(
            self.d, self.owner, active, self.folder_maps, "characters", "Bob"))


if __name__ == "__main__":
    unittest.main()
