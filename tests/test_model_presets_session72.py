"""Session 72 tests: per-list Active / Inactive (Library + Builder lists).

Three parts:
- backend: the memoising ActiveChecker (must agree with is_entry_active_for),
  load_active_context, folder / whole-library toggles per list, carry-over
  into every model file on rename / delete / folder ops / cascades, wake-once
  for duplicate and for saved-with-bindings.
- Library: the Model: selector (own-list models only, follows the active
  model, sticky otherwise), auto-inactive rows, toggles writing explicit
  states, wake-once through Assign, the user's walk-through.
- Builder: every list helper reads the ACTIVE model's owner map and the
  combos are rebuilt when the model changes; Default unchanged.

    QT_QPA_PLATFORM=offscreen python -m unittest tests.test_model_presets_session72 -v
"""
import os
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtWidgets import QApplication

_app = QApplication.instance() or QApplication(sys.argv)

from backend.constants import (
    ACTIVE_ENTRY_ACTIVE,
    ACTIVE_ENTRY_INACTIVE,
    ACTIVE_LORA_PROFILE_SETTING,
    CATEGORIES,
    LORA_SOURCE_DEFAULT,
)
from backend.file_manager import (
    add_lora_profile,
    create_character_variation,
    delete_character_with_dependents,
    delete_folder_active_all_owners,
    delete_lora_profile,
    duplicate_character_variation,
    get_active_character_parent_list,
    get_active_file_list,
    init_folders,
    is_entry_active,
    is_entry_active_for,
    list_active_character_variations,
    list_active_outfit_options_for_character,
    load_active_context,
    load_active_map,
    load_active_map_for,
    make_active_checker,
    note_lora_assigned,
    note_lora_assigned_for_bindings,
    owner_active_file_ids,
    owner_active_map_path,
    remove_entry_active_all_owners,
    rename_character_with_dependents,
    rename_entry_active_all_owners,
    rename_folder_active_all_owners,
    save_active_map_for,
    load_library_meta,
    save_library_meta,
    set_entries_active,
    set_entries_active_for,
    set_folders_active_for,
    set_lora_binding,
    set_lora_source,
    set_whole_library_active_for,
    update_library_meta,
)
import shutil
import main as main_module
from ui.tabs import library_tab as library_module
from tests.test_builder_variations_session60 import BuilderVariantCase
from tests.test_library_variations_session59 import LibraryVariationCase, _touch

A = "Old\\a.safetensors"
B = "New\\b.safetensors"
ALPHA = 140  # alpha of the dim colour used for inactive rows


def quiet_bind(data_dir, cat, name, pid, path):
    """Writes a binding like LEGACY data would have it: no wake-once."""
    if not pid:
        update_library_meta(data_dir, cat, name, lora=path, lora_strength=1.0)
        return
    loras = dict(load_library_meta(data_dir, cat, name)["loras"])
    loras[pid] = {"lora": path, "strength": 1.0}
    update_library_meta(data_dir, cat, name, loras=loras)


def pump():
    for _ in range(3):
        _app.processEvents()


class DataCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.d = self._tmp.name
        init_folders(self.d, CATEGORIES)
        for cat, names in {"characters": ["Alice", "Bob", "Cara"],
                           "styles": ["Noir"], "scenarios": ["Beach"],
                           "outfits": ["Alice_Canon_1", "Alice_Canon_2", "Hat"]}.items():
            for n in names:
                _touch(self.d, cat, n, n.lower())
        self.m1 = add_lora_profile(self.d, "Anima")["id"]
        self.m2 = add_lora_profile(self.d, "Zit")["id"]

    def tearDown(self):
        self._tmp.cleanup()

    def bind(self, cat, name, pid, path):
        set_lora_binding(self.d, cat, name, pid, path, 1.0)


# ---------------------------------------------------------------------------
# backend
# ---------------------------------------------------------------------------
class TestCheckerAgreesWithReference(DataCase):
    def _all(self):
        return [(c, n) for c, names in {
            "characters": ["Alice", "Bob", "Cara", self.var],
            "styles": ["Noir"], "scenarios": ["Beach"],
            "outfits": ["Alice_Canon_1", "Hat"]}.items() for n in names]

    def setUp(self):
        super().setUp()
        self.var = create_character_variation(self.d, "Alice", label="fox")
        self.bind("characters", "Alice", None, A)       # parent: Default only
        self.bind("characters", "Bob", self.m1, A)      # Bob: here only
        self.bind("characters", "Cara", self.m2, B)     # Cara: elsewhere only
        self.bind("characters", self.var, self.m2, B)   # variation own binding
        self.bind("styles", "Noir", None, A)
        self.fm = {"characters": {"Cara": "Folder"}}

    def test_every_entry_every_context(self):
        set_entries_active_for(self.d, self.m1, "characters", ["Bob"], False)
        save_active_map_for(self.d, self.m2, {"characters": {
            "entries": {"Alice": ACTIVE_ENTRY_ACTIVE}, "folders": {"Folder"}}})
        set_lora_source(self.d, self.m2, LORA_SOURCE_DEFAULT)
        for owner in (None, self.m1, self.m2, "ghost"):
            res_owner, amap = load_active_context(self.d, owner)
            chk = make_active_checker(self.d, owner, amap, self.fm)
            for cat, name in self._all():
                self.assertEqual(
                    chk(cat, name),
                    is_entry_active_for(self.d, owner, amap, self.fm, cat, name),
                    (owner, cat, name))

    def test_default_checker_is_the_old_function(self):
        amap = load_active_map(owner_active_map_path(self.d, None))
        set_entries_active(amap, owner_active_map_path(self.d, None), "styles", ["Noir"], False)
        amap = load_active_map(owner_active_map_path(self.d, None))
        chk = make_active_checker(self.d, None, amap, self.fm)
        for cat, name in self._all():
            self.assertEqual(chk(cat, name), is_entry_active(amap, self.fm, cat, name))

    def test_entry_state_ignores_folders_but_call_does_not(self):
        save_active_map_for(self.d, self.m1, {"characters": {
            "entries": {}, "folders": {"Folder"}}})
        _o, amap = load_active_context(self.d, self.m1)
        chk = make_active_checker(self.d, self.m1, amap, self.fm)
        self.assertTrue(chk.entry_state("characters", "Bob"))
        self.assertFalse(chk("characters", "Cara"))   # filed in the inactive folder
        self.assertFalse(chk.entry_state("characters", "Cara"))  # auto: LoRA elsewhere only

    def test_variation_inherits_for_auto_rule(self):
        var2 = create_character_variation(self.d, "Alice", label="plain")
        # parent has a Default LoRA only -> variation without own binding
        # inherits it -> auto-inactive under m1.
        _o, amap = load_active_context(self.d, self.m1)
        chk = make_active_checker(self.d, self.m1, amap, {})
        self.assertFalse(chk("characters", var2))
        self.bind("characters", "Alice", self.m1, B)
        chk = make_active_checker(self.d, self.m1, amap, {})
        self.assertTrue(chk("characters", var2))

    def test_is_auto(self):
        set_entries_active_for(self.d, self.m1, "characters", ["Bob"], True)
        _o, amap = load_active_context(self.d, self.m1)
        chk = make_active_checker(self.d, self.m1, amap, {})
        self.assertFalse(chk.is_auto("characters", "Bob"))
        self.assertTrue(chk.is_auto("characters", "Cara"))
        dchk = make_active_checker(self.d, None, {}, {})
        self.assertFalse(dchk.is_auto("characters", "Cara"))


class TestLoadActiveContext(DataCase):
    def test_default_unknown_and_own(self):
        self.assertEqual(load_active_context(self.d, None)[0], None)
        self.assertEqual(load_active_context(self.d, "ghost")[0], None)
        self.assertEqual(load_active_context(self.d, self.m1)[0], self.m1)

    def test_shared_model_gets_default_map(self):
        set_entries_active(load_active_map(owner_active_map_path(self.d, None)),
                           owner_active_map_path(self.d, None), "styles", ["Noir"], False)
        set_lora_source(self.d, self.m1, LORA_SOURCE_DEFAULT)
        owner, amap = load_active_context(self.d, self.m1)
        self.assertIsNone(owner)
        self.assertEqual(amap["styles"]["entries"], {"Noir"})

    def test_shared_model_uses_source_owner_map(self):
        set_entries_active_for(self.d, self.m1, "styles", ["Noir"], False)
        set_lora_source(self.d, self.m2, self.m1)
        owner, amap = load_active_context(self.d, self.m2)
        self.assertEqual(owner, self.m1)
        self.assertEqual(amap["styles"]["entries"], {"Noir": ACTIVE_ENTRY_INACTIVE})


class TestBuilderFacingLists(DataCase):
    def test_auto_inactive_hidden_awake_shown(self):
        self.bind("characters", "Alice", None, A)
        self.bind("characters", "Bob", self.m1, B)
        owner, amap = load_active_context(self.d, self.m1)
        names = get_active_file_list(self.d, "characters", {}, amap, owner_id=owner)
        self.assertEqual(names, ["Bob", "Cara"])  # Alice: LoRA only elsewhere
        # Default list unchanged: everything.
        self.assertEqual(
            get_active_file_list(self.d, "characters", {}, {}, owner_id=None),
            ["Alice", "Bob", "Cara"])

    def test_styles_and_scenarios_never_auto_inactive(self):
        self.bind("characters", "Alice", None, A)
        owner, amap = load_active_context(self.d, self.m1)
        self.assertEqual(get_active_file_list(self.d, "styles", {}, amap, owner_id=owner), ["Noir"])
        self.assertEqual(get_active_file_list(self.d, "scenarios", {}, amap, owner_id=owner), ["Beach"])

    def test_parent_variation_and_outfit_lists_follow_the_owner(self):
        v = create_character_variation(self.d, "Alice", label="fox")
        self.bind("characters", "Alice", self.m1, A)     # parent here
        self.bind("characters", v, self.m2, B)           # variation elsewhere
        owner, amap = load_active_context(self.d, self.m1)
        self.assertEqual(get_active_character_parent_list(self.d, {}, amap, owner_id=owner),
                         ["Alice", "Bob", "Cara"])
        # D5: no own binding under m1 -> the variation inherits the parent's
        rows = list_active_character_variations(self.d, "Alice", {}, amap, owner_id=owner)
        self.assertEqual(rows, [("fox", v)])
        # parent carries a LoRA only elsewhere -> parent and variation hidden
        self.bind("characters", "Alice", self.m1, "")
        self.bind("characters", "Alice", self.m2, A)
        owner, amap = load_active_context(self.d, self.m1)
        self.assertEqual(list_active_character_variations(
            self.d, "Alice", {}, amap, owner_id=owner), [])
        set_entries_active_for(self.d, self.m1, "outfits", ["Alice_Canon_2"], False)
        _o, amap = load_active_context(self.d, self.m1)
        opts = list_active_outfit_options_for_character(
            self.d, "Alice", {}, amap, owner_id=owner)
        self.assertEqual(opts[:2], ["None", "Canon 1"])
        self.assertNotIn("Canon 2", opts)


class TestTogglesPerList(DataCase):
    def test_folder_toggle_own_and_default(self):
        set_folders_active_for(self.d, self.m1, "characters", ["F"], False)
        self.assertEqual(load_active_map_for(self.d, self.m1)["characters"]["folders"], {"F"})
        self.assertFalse(os.path.exists(owner_active_map_path(self.d, None)))
        set_folders_active_for(self.d, self.m1, "characters", ["F"], True)
        self.assertFalse(os.path.exists(owner_active_map_path(self.d, self.m1)))
        set_folders_active_for(self.d, None, "styles", ["G"], False)
        self.assertEqual(load_active_map(owner_active_map_path(self.d, None))["styles"]["folders"], {"G"})

    def test_whole_library_own_writes_explicit_states(self):
        names = {"characters": ["Alice", "Bob"]}
        set_whole_library_active_for(self.d, self.m1, names, {"characters": ["F"]}, False)
        m = load_active_map_for(self.d, self.m1)["characters"]
        self.assertEqual(m["entries"], {"Alice": "inactive", "Bob": "inactive"})
        self.assertEqual(m["folders"], {"F"})
        set_whole_library_active_for(self.d, self.m1, names, {"characters": ["F"]}, True)
        m = load_active_map_for(self.d, self.m1)["characters"]
        self.assertEqual(m["entries"], {"Alice": "active", "Bob": "active"})
        self.assertEqual(m["folders"], set())
        self.assertFalse(os.path.exists(owner_active_map_path(self.d, None)))

    def test_whole_library_default_matches_old_behaviour(self):
        set_whole_library_active_for(self.d, None, {"styles": ["Noir"]}, {"styles": ["G"]}, False)
        m = load_active_map(owner_active_map_path(self.d, None))["styles"]
        self.assertEqual((m["entries"], m["folders"]), ({"Noir"}, {"G"}))
        set_whole_library_active_for(self.d, None, {"styles": ["Noir"]}, {}, True)
        self.assertEqual(load_active_map(owner_active_map_path(self.d, None)), {})


class TestCarryOverIntoEveryModelFile(DataCase):
    def setUp(self):
        super().setUp()
        for pid in (self.m1, self.m2):
            set_entries_active_for(self.d, pid, "styles", ["Noir"], False)
            set_folders_active_for(self.d, pid, "styles", ["Dark/Sub"], False)

    def test_owner_file_ids(self):
        self.assertEqual(sorted(owner_active_file_ids(self.d)), sorted([self.m1, self.m2]))

    def test_no_files_no_ids(self):
        self.assertEqual(owner_active_file_ids(os.path.join(self.d, "nope")), [])

    def test_rename_and_remove_entry(self):
        rename_entry_active_all_owners(self.d, "styles", "Noir", "Noir2")
        for pid in (self.m1, self.m2):
            self.assertEqual(load_active_map_for(self.d, pid)["styles"]["entries"],
                             {"Noir2": "inactive"})
        remove_entry_active_all_owners(self.d, "styles", "Noir2")
        for pid in (self.m1, self.m2):
            self.assertEqual(load_active_map_for(self.d, pid)["styles"]["entries"], {})

    def test_folder_rename_and_delete(self):
        rename_folder_active_all_owners(self.d, "styles", "Dark", "Night")
        for pid in (self.m1, self.m2):
            self.assertEqual(load_active_map_for(self.d, pid)["styles"]["folders"], {"Night/Sub"})
        delete_folder_active_all_owners(self.d, "styles", "Night")
        for pid in (self.m1, self.m2):
            self.assertEqual(load_active_map_for(self.d, pid).get("styles", {}).get("folders", set()), set())

    def test_dormant_list_file_is_maintained_too(self):
        set_lora_source(self.d, self.m2, LORA_SOURCE_DEFAULT)
        rename_entry_active_all_owners(self.d, "styles", "Noir", "Noir2")
        set_lora_source(self.d, self.m2, "own")
        self.assertEqual(load_active_map_for(self.d, self.m2)["styles"]["entries"],
                         {"Noir2": "inactive"})

    def test_character_cascade_rename_and_delete(self):
        v = create_character_variation(self.d, "Alice", label="fox")
        for pid in (self.m1, self.m2):
            set_entries_active_for(self.d, pid, "characters", ["Alice", v], False)
            set_entries_active_for(self.d, pid, "outfits", ["Alice_Canon_1"], False)
        res = rename_character_with_dependents(self.d, "Alice", "Alicia")
        self.assertTrue(res["renamed"])
        new_v = res["variations"][0]
        for pid in (self.m1, self.m2):
            m = load_active_map_for(self.d, pid)
            self.assertEqual(set(m["characters"]["entries"]), {"Alicia", new_v})
            self.assertEqual(set(m["outfits"]["entries"]), {"Alicia_Canon_1"})
        delete_character_with_dependents(self.d, "Alicia")
        for pid in (self.m1, self.m2):
            m = load_active_map_for(self.d, pid)
            self.assertEqual(m.get("characters", {}).get("entries", {}), {})
            self.assertEqual(m.get("outfits", {}).get("entries", {}), {})


class TestWakeOnWrite(DataCase):
    def test_bindings_helper(self):
        woke = note_lora_assigned_for_bindings(
            self.d, "characters", "Bob",
            {self.m1: {"lora": A, "strength": 1}, self.m2: {"lora": "", "strength": 1}, "x": {}})
        self.assertEqual(woke, [self.m1])
        self.assertEqual(load_active_map_for(self.d, self.m1)["characters"]["entries"],
                         {"Bob": ACTIVE_ENTRY_ACTIVE})
        self.assertFalse(os.path.exists(owner_active_map_path(self.d, self.m2)))

    def test_bindings_helper_keeps_explicit_inactive(self):
        set_entries_active_for(self.d, self.m1, "characters", ["Bob"], False)
        woke = note_lora_assigned_for_bindings(
            self.d, "characters", "Bob", {self.m1: {"lora": A, "strength": 1}})
        self.assertEqual(woke, [])
        self.assertEqual(load_active_map_for(self.d, self.m1)["characters"]["entries"],
                         {"Bob": ACTIVE_ENTRY_INACTIVE})

    def test_shared_model_binding_wakes_nothing(self):
        set_lora_source(self.d, self.m1, LORA_SOURCE_DEFAULT)
        self.assertEqual(note_lora_assigned_for_bindings(
            self.d, "characters", "Bob", {self.m1: {"lora": A, "strength": 1}}), [])

    def test_duplicate_variation_wakes(self):
        v = create_character_variation(self.d, "Alice", label="fox")
        self.bind("characters", v, self.m1, A)
        copy = duplicate_character_variation(self.d, v)
        self.assertEqual(load_active_map_for(self.d, self.m1)["characters"]["entries"],
                         {v: ACTIVE_ENTRY_ACTIVE, copy: ACTIVE_ENTRY_ACTIVE})


# ---------------------------------------------------------------------------
# Library
# ---------------------------------------------------------------------------
class LibCase(LibraryVariationCase):
    def setUp(self):
        super().setUp()
        _touch(self.data_dir, "characters", "Cara", "cara")
        _touch(self.data_dir, "styles", "Noir", "noir")
        self.tab._available_loras = [A, B]
        self.tab.comfy_connected = True
        self.tab._refresh_lib_lora_visibility(True)
        self.m1 = self.add_model("Anima")
        self.m2 = self.add_model("Zit")
        self.tab.switch_library_category("characters")

    def add_model(self, name):
        pid = add_lora_profile(self.data_dir, name)["id"]
        self.tab.reload_lora_profiles()
        return pid

    def choose(self, pid):
        combo = self.tab.combo_lib_lora_model
        combo.setCurrentIndex(combo.findData(pid))
        pump()

    def assign(self, path):
        with patch.object(library_module.LoraAssignDialog, "get_selected_lora",
                          staticmethod(lambda *a, **k: path)):
            self.tab.btn_lib_lora_assign.click()

    def dim(self, base):
        item = self.tab._find_entry_item(base)
        self.assertIsNotNone(item, base)
        return item.foreground(0).color().alpha() == ALPHA

    def order(self):
        t = self.tab.tree_library
        return [t.topLevelItem(i).data(0, 256)["base"]
                for i in range(t.topLevelItemCount())
                if t.topLevelItem(i).data(0, 256).get("kind") == "entry"]

    def toggle(self, names, active):
        self.tab._set_active_and_refresh(names, [], active)

    def files(self):
        return sorted(f for f in os.listdir(self.data_dir) if f.startswith("_active"))


class TestSelector(LibCase):
    def test_only_default_and_own_list_models(self):
        set_lora_source(self.data_dir, self.m2, LORA_SOURCE_DEFAULT)
        self.tab.reload_lora_profiles()
        self.select("Alice")
        c = self.tab.combo_lib_lora_model
        self.assertEqual([c.itemText(i) for i in range(c.count())], ["Default", "Anima"])

    def test_shared_to_other_model_also_hidden(self):
        set_lora_source(self.data_dir, self.m2, self.m1)
        self.tab.reload_lora_profiles()
        c = self.tab.combo_lib_lora_model
        self.assertEqual([c.itemData(i) for i in range(c.count())], [None, self.m1])

    def test_follows_active_model_owner(self):
        set_lora_source(self.data_dir, self.m2, self.m1)
        self.tab.reload_lora_profiles()
        self.tab.follow_active_model(self.m2)
        self.assertEqual(self.tab.lib_edit_profile, self.m1)
        self.assertEqual(self.tab.combo_lib_lora_model.currentData(), self.m1)
        self.tab.follow_active_model("")
        self.assertIsNone(self.tab.lib_edit_profile)
        self.assertIsNone(self.tab.combo_lib_lora_model.currentData())

    def test_default_sharing_model_follows_to_default(self):
        set_lora_source(self.data_dir, self.m1, LORA_SOURCE_DEFAULT)
        self.tab.reload_lora_profiles()
        self.tab.lib_edit_profile = self.m2
        self.tab.follow_active_model(self.m1)
        self.assertIsNone(self.tab.lib_edit_profile)

    def test_sticky_between_active_model_changes(self):
        self.select("Alice")
        self.choose(self.m1)
        self.select("Bob")
        self.assertEqual(self.tab.lib_edit_profile, self.m1)

    def test_follow_same_owner_is_a_noop(self):
        self.choose(self.m1)
        with patch.object(self.tab, "refresh_library_list") as refresh:
            self.tab.follow_active_model(self.m1)
        refresh.assert_not_called()

    def test_model_that_stops_owning_falls_back_to_its_owner(self):
        self.choose(self.m2)
        set_lora_source(self.data_dir, self.m2, self.m1)
        self.tab.reload_lora_profiles()
        self.assertEqual(self.tab.lib_edit_profile, self.m1)

    def test_deleted_model_falls_back_to_default(self):
        self.choose(self.m2)
        delete_lora_profile(self.data_dir, self.m2)
        self.tab.reload_lora_profiles()
        self.assertIsNone(self.tab.lib_edit_profile)


class TestDisplayPerContext(LibCase):
    def setUp(self):
        super().setUp()
        quiet_bind(self.data_dir, "characters", "Alice", None, A)   # Default only
        quiet_bind(self.data_dir, "characters", "Bob", self.m1, B)  # Anima only

    def test_default_context_everything_active(self):
        self.assertEqual([self.dim(n) for n in ("Alice", "Bob", "Cara")], [False] * 3)

    def test_model_context_dims_auto_inactive_and_sinks_it(self):
        self.choose(self.m1)
        self.assertTrue(self.dim("Alice"))
        self.assertFalse(self.dim("Bob"))
        self.assertFalse(self.dim("Cara"))
        self.assertEqual(self.order(), ["Bob", "Cara", "Alice"])

    def test_back_to_default_restores(self):
        self.choose(self.m1)
        self.choose(None)
        self.assertFalse(self.dim("Alice"))
        self.assertEqual(self.order(), ["Alice", "Bob", "Cara"])

    def test_styles_never_dimmed_in_a_model(self):
        self.choose(self.m1)
        self.tab.switch_library_category("styles")
        self.assertFalse(self.dim("Noir"))

    def test_toggle_in_model_writes_only_that_models_file(self):
        self.choose(self.m1)
        self.toggle(["Cara"], False)
        self.assertEqual(self.files(), [f"_active_{self.m1}.json"])
        self.assertTrue(self.dim("Cara"))
        self.choose(None)
        self.assertFalse(self.dim("Cara"))

    def test_toggle_in_default_writes_only_default_file(self):
        self.toggle(["Cara"], False)
        self.assertEqual(self.files(), ["_active.json"])
        self.choose(self.m1)
        self.assertFalse(self.dim("Cara"))

    def test_marking_auto_inactive_entry_active_is_explicit(self):
        self.choose(self.m1)
        self.toggle(["Alice"], True)
        self.assertFalse(self.dim("Alice"))
        self.assertEqual(load_active_map_for(self.data_dir, self.m1)["characters"]["entries"],
                         {"Alice": "active"})

    def test_library_changed_emitted_on_toggle(self):
        self.choose(self.m1)
        seen = []
        self.tab.library_changed.connect(lambda: seen.append(1))
        self.toggle(["Cara"], False)
        self.assertEqual(seen, [1])

    def test_folder_toggle_in_model_context(self):
        self.choose(self.m1)
        self.tab._set_active_and_refresh([], ["Fold"], False)
        self.assertEqual(load_active_map_for(self.data_dir, self.m1)["characters"]["folders"], {"Fold"})
        self.assertFalse(os.path.exists(os.path.join(self.data_dir, "_active.json")))

    def test_bulk_buttons_in_model_context(self):
        self.choose(self.m1)
        self.tab.tree_library.clearSelection()
        self.tab._bulk_set_active(False)
        self.assertTrue(all(self.dim(n) for n in ("Alice", "Bob", "Cara")))
        self.assertFalse(os.path.exists(os.path.join(self.data_dir, "_active.json")))
        self.tab._bulk_set_active(True)
        self.assertFalse(any(self.dim(n) for n in ("Alice", "Bob", "Cara")))

    def test_bulk_buttons_default_context_unchanged(self):
        self.tab.tree_library.clearSelection()
        self.tab._bulk_set_active(False)
        self.assertEqual(self.files(), ["_active.json"])
        self.assertTrue(self.dim("Alice"))
        self.tab._bulk_set_active(True)
        self.assertFalse(self.dim("Alice"))


class TestWalkThrough(LibCase):
    """The S72 'Done when': own list -> other-model LoRA entries start
    Inactive -> assign wakes -> set Inactive stays -> styles never."""

    def test_full_walkthrough(self):
        quiet_bind(self.data_dir, "characters", "Alice", None, A)
        self.choose(self.m1)
        self.assertTrue(self.dim("Alice"))
        self.select("Alice")
        self.assign(B)                                # wake once
        self.assertFalse(self.dim("Alice"))
        self.assertEqual(load_active_map_for(self.data_dir, self.m1)["characters"]["entries"],
                         {"Alice": "active"})
        self.toggle(["Alice"], False)                 # user sets it Inactive again
        self.assertTrue(self.dim("Alice"))
        self.select("Alice")
        self.assign(A)                                # re-assign: must stay Inactive
        self.assertTrue(self.dim("Alice"))
        self.assertEqual(load_active_map_for(self.data_dir, self.m1)["characters"]["entries"],
                         {"Alice": "inactive"})

    def test_assign_in_default_context_writes_no_state(self):
        self.select("Alice")
        self.assign(A)
        self.assertEqual(self.files(), [])

    def test_assign_keeps_the_entry_selected_in_the_editor(self):
        quiet_bind(self.data_dir, "characters", "Alice", None, A)
        self.choose(self.m1)
        self.select("Alice")
        self.assign(B)
        self.assertEqual(self.tab.selected_file, "Alice")
        self.assertIsNotNone(self.tab.tree_library.currentItem())

    def test_wake_emits_library_changed_once(self):
        quiet_bind(self.data_dir, "characters", "Alice", None, A)
        self.choose(self.m1)
        self.select("Alice")
        seen = []
        self.tab.library_changed.connect(lambda: seen.append(1))
        self.assign(B)
        self.assign(A)
        self.assertEqual(seen, [1])  # second assign: nothing to wake

    def test_clear_refreshes_auto_state(self):
        quiet_bind(self.data_dir, "characters", "Cara", self.m1, B)
        quiet_bind(self.data_dir, "characters", "Cara", self.m2, A)
        self.choose(self.m1)
        self.select("Cara")
        # Cara carries a LoRA here -> active; clearing it leaves one under
        # another list only -> auto-inactive.
        self.assertFalse(self.dim("Cara"))
        self.tab._clear_lib_lora()
        self.assertTrue(self.dim("Cara"))

    def test_new_entry_assigned_before_first_save_wakes_on_save(self):
        self.choose(self.m1)
        self.tab.start_new_library_entry(keep_category=True)
        self.tab.ent_lib_name.setText("Newbie")
        self.tab.txt_lib_tags.setPlainText("newbie")
        self.assign(B)
        self.assertEqual(self.files(), [])           # nothing written yet
        self.tab.save_to_library()
        self.assertEqual(load_active_map_for(self.data_dir, self.m1)["characters"]["entries"],
                         {"Newbie": "active"})

    def test_pending_wake_dropped_when_switching_entries(self):
        self.choose(self.m1)
        self.tab.start_new_library_entry(keep_category=True)
        self.assign(B)
        self.select("Bob")
        self.assertEqual(self.tab._pending_wake_profiles, set())

    def test_shared_model_never_writes_state(self):
        set_lora_source(self.data_dir, self.m2, LORA_SOURCE_DEFAULT)
        self.tab.reload_lora_profiles()
        self.assertEqual(self.files(), [])


class TestLibraryCarryOver(LibCase):
    def test_rename_through_save_carries_model_state(self):
        self.choose(self.m1)
        self.toggle(["Bob"], False)
        self.select("Bob")
        self.tab.ent_lib_name.setText("Bobby")
        self.tab.save_to_library()
        self.assertEqual(load_active_map_for(self.data_dir, self.m1)["characters"]["entries"],
                         {"Bobby": "inactive"})
        self.assertTrue(self.dim("Bobby"))

    def test_delete_removes_model_state(self):
        self.choose(self.m1)
        self.toggle(["Bob"], False)
        self.select("Bob")
        self.tab.delete_library_entry()
        self.assertEqual(load_active_map_for(self.data_dir, self.m1).get("characters", {}).get("entries", {}), {})

    def test_duplicate_wakes_copy_with_binding(self):
        quiet_bind(self.data_dir, "characters", "Bob", self.m1, B)
        self.choose(self.m1)
        self.select("Bob")
        self.tab.duplicate_library_entry()
        self.assertEqual(load_active_map_for(self.data_dir, self.m1)["characters"]["entries"],
                         {"Bob_copy": "active"})

    def test_folder_rename_and_delete_carry(self):
        self.choose(self.m1)
        self.tab._set_active_and_refresh([], ["Old"], False)
        with patch.object(library_module.LibraryFolderDialog, "get_folder_name",
                          staticmethod(lambda *a, **k: "New")):
            self.tab._rename_library_folder("Old")
        self.assertEqual(load_active_map_for(self.data_dir, self.m1)["characters"]["folders"], {"New"})
        self.tab._delete_library_folder("New")
        self.assertEqual(load_active_map_for(self.data_dir, self.m1).get("characters", {}).get("folders", set()), set())


# ---------------------------------------------------------------------------
# Builder
# ---------------------------------------------------------------------------
class TestBuilderLists(BuilderVariantCase):
    def setUp(self):
        super().setUp()
        _touch(self.data_dir, "characters", "Cara", "cara")
        _touch(self.data_dir, "styles", "Noir", "noir")
        self.m1 = add_lora_profile(self.data_dir, "Anima")["id"]
        self.m2 = add_lora_profile(self.data_dir, "Zit")["id"]
        set_lora_binding(self.data_dir, "characters", "Alice", None, A, 1.0)
        set_lora_binding(self.data_dir, "characters", "Bob", self.m1, B, 1.0)

    def activate(self, pid):
        self.builder.settings[ACTIVE_LORA_PROFILE_SETTING] = pid or ""

    def whos(self):
        return self.builder._lib_active_character_parents()

    def test_default_active_sees_everything(self):
        self.assertEqual(self.whos(), ["Alice", "Bob", "Cara"])

    def test_active_model_applies_its_owner_rule(self):
        self.activate(self.m1)
        self.assertEqual(self.whos(), ["Bob", "Cara"])
        self.activate(self.m2)
        self.assertEqual(self.whos(), ["Cara"])
        self.activate(None)
        self.assertEqual(self.whos(), ["Alice", "Bob", "Cara"])

    def test_explicit_state_overrides_auto(self):
        set_entries_active_for(self.data_dir, self.m1, "characters", ["Alice"], True)
        self.activate(self.m1)
        self.assertEqual(self.whos(), ["Alice", "Bob", "Cara"])

    def test_shared_model_reads_default_list(self):
        set_lora_source(self.data_dir, self.m1, LORA_SOURCE_DEFAULT)
        self.activate(self.m1)
        self.assertEqual(self.whos(), ["Alice", "Bob", "Cara"])

    def test_shared_model_reads_source_owner_list(self):
        set_entries_active_for(self.data_dir, self.m1, "characters", ["Cara"], False)
        set_lora_source(self.data_dir, self.m2, self.m1)
        self.activate(self.m2)
        self.assertEqual(self.whos(), ["Bob"])

    def test_style_list_per_model(self):
        set_entries_active_for(self.data_dir, self.m1, "styles", ["Noir"], False)
        self.assertEqual(self.builder._lib_active_file_list("styles"), ["Noir"])
        self.activate(self.m1)
        self.assertEqual(self.builder._lib_active_file_list("styles"), [])

    def test_variant_and_outfit_helpers_use_the_model(self):
        v = self.v1
        set_lora_binding(self.data_dir, "characters", "Alice", self.m1, B, 1.0)
        set_lora_binding(self.data_dir, "characters", v, self.m2, A, 1.0)
        self.activate(self.m1)
        # D5: the variation has no own binding under m1 -> inherits Alice's
        self.assertEqual([r[1] for r in self.builder._variant_combo_items("Alice")[1:]], [v])
        set_entries_active_for(self.data_dir, self.m1, "outfits", ["Alice_Canon_2"], False)
        self.assertEqual(self.builder._lib_active_outfit_options("Alice"),
                         ["None", "Canon 1"])
        shown = [p[1] for p in self.builder._lib_active_outfit_display_options("Alice")]
        self.assertEqual(shown, ["None", "Canon 1"])

    def test_model_switch_rebuilds_combos(self):
        slot = self.add_slot()
        combo = slot["char_combo"]
        self.builder.refresh_library_backed_combos()
        self.assertGreaterEqual(combo.findText("Alice"), 0)
        self.activate(self.m2)
        self.builder.refresh_lora_model()
        self.assertEqual(combo.findText("Alice"), -1)
        self.assertEqual(combo.findText("Bob"), -1)
        self.assertGreaterEqual(combo.findText("Cara"), 0)
        self.activate(None)
        self.builder.refresh_lora_model()
        self.assertGreaterEqual(combo.findText("Alice"), 0)

    def test_already_picked_value_survives_a_switch(self):
        slot = self.add_slot("Alice")
        self.activate(self.m1)
        self.builder.refresh_lora_model()
        self.assertEqual(slot["char_combo"].current_value(), "Alice")
        self.assertEqual(slot["char_combo"].findText("Alice"), -1)

    def test_style_combo_follows_model(self):
        set_entries_active_for(self.data_dir, self.m1, "styles", ["Noir"], False)
        self.activate(self.m1)
        self.builder.refresh_lora_model()
        self.assertEqual(self.builder.combo_style.findText("Noir"), -1)
        self.activate(None)
        self.builder.refresh_lora_model()
        self.assertGreaterEqual(self.builder.combo_style.findText("Noir"), 0)

    def test_wake_in_library_reaches_builder(self):
        set_lora_binding(self.data_dir, "characters", "Alice", self.m1, B, 1.0)  # wakes Alice
        self.activate(self.m1)
        self.assertIn("Alice", self.whos())

    def test_default_user_without_models_is_unchanged(self):
        for pid in (self.m1, self.m2):
            delete_lora_profile(self.data_dir, pid)
        self.activate(None)
        self.assertEqual(self.whos(), ["Alice", "Bob", "Cara"])
        self.assertEqual(self.builder._active_list_context()[0], None)


def _make_window(root):
    p = patch.object(main_module, "_app_root_dir", lambda: root)
    p.start()
    w = main_module.MainWindow()
    p.stop()
    w._request_model_files = lambda: None
    w._model_files_loading = False
    return w


class TestSettingsToLibraryWiring(unittest.TestCase):
    """A real MainWindow against a temp root: switching the active model
    in Settings moves the Library selector; startup starts in the active
    model's list. One shared window (building it is slow)."""

    @classmethod
    def setUpClass(cls):
        cls.root = tempfile.mkdtemp(prefix="pf_s72_")
        cls.w = _make_window(cls.root)

    @classmethod
    def tearDownClass(cls):
        cls.w.close()
        cls.w.deleteLater()
        shutil.rmtree(cls.root, ignore_errors=True)

    def test_switching_active_model_moves_the_selector(self):
        w = self.w
        pid = add_lora_profile(w.data_dir, "Anima")["id"]
        w._refresh_lora_models_card()
        w._notify_lora_profiles_changed()
        combo = w.settings_combo_lora_active
        combo.setCurrentIndex(combo.findData(pid))
        self.assertEqual(w.tab_library.lib_edit_profile, pid)
        combo.setCurrentIndex(combo.findData(""))
        self.assertIsNone(w.tab_library.lib_edit_profile)

    def test_shared_active_model_points_selector_at_its_owner(self):
        w = self.w
        a = add_lora_profile(w.data_dir, "Base")["id"]
        b = add_lora_profile(w.data_dir, "Finetune")["id"]
        set_lora_source(w.data_dir, b, a)
        w._refresh_lora_models_card()
        w._notify_lora_profiles_changed()
        combo = w.settings_combo_lora_active
        combo.setCurrentIndex(combo.findData(b))
        self.assertEqual(w.tab_library.lib_edit_profile, a)
        combo.setCurrentIndex(combo.findData(""))


class TestStartupFollowsActiveModel(unittest.TestCase):
    def test_startup_follows_the_saved_active_model(self):
        root = tempfile.mkdtemp(prefix="pf_s72b_")
        self.addCleanup(shutil.rmtree, root, True)
        data = os.path.join(root, "prompt_forge_data")
        os.makedirs(data, exist_ok=True)
        init_folders(data, CATEGORIES)
        pid = add_lora_profile(data, "Anima")["id"]
        import json
        with open(os.path.join(data, "_settings.json"), "w", encoding="utf-8") as f:
            json.dump({ACTIVE_LORA_PROFILE_SETTING: pid}, f)
        w = _make_window(root)
        self.addCleanup(lambda: (w.close(), w.deleteLater()))
        self.assertEqual(w.tab_library.lib_edit_profile, pid)


if __name__ == "__main__":
    unittest.main()
