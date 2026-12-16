"""Session 69 — backend only: Models as presets, LoRA list owner and
per-owner Active maps.

No UI is touched here. Covers:
  - the tolerant _lora_profiles.json reader/writer (legacy file loads
    unchanged; preset fields round-trip; garbage/out-of-range values are
    dropped or clamped; unknown keys survive);
  - lora_source resolution (own / default / shared), no chains, no
    cycles, dependent guard and the D18 dormant-data round trip;
  - delete (dependents re-pointed, active file removed, bindings
    pruned) and duplicate (fields and source copied, bindings not);
  - the per-list Active map: Default byte-identical, three-valued entry
    states, the D21 auto rule, wake-once, carry-over on rename/delete/
    folder ops, import copying _active_<id>.json;
  - owner-aware prompt_builder helpers and the D9 in-use restriction in
    the dependency scan / apply.

Run headless with:
    python -m unittest tests.test_model_presets_session69 -v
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
    LORA_PROFILE_DEFAULT_NAME,
    LORA_SOURCE_DEFAULT,
    LORA_SOURCE_OWN,
    MAX_LORA_PROFILES,
    MODEL_CFG_MAX,
    MODEL_STEPS_MAX,
)
from backend.file_manager import (
    LoraProfileError,
    add_lora_profile,
    create_character_variation,
    delete_folder_active_entries_for,
    delete_lora_profile,
    duplicate_lora_profile,
    export_library,
    extract_library_zip,
    get_active_file_list,
    get_lora_binding,
    get_model_preset,
    init_folders,
    is_entry_active,
    is_entry_active_for,
    load_active_map,
    load_active_map_for,
    load_library_meta,
    load_lora_profiles,
    lora_profile_binding_entries,
    lora_profiles_path,
    merge_imported_library,
    note_lora_assigned,
    owner_active_map_path,
    own_list_profile_ids,
    remove_entry_active_entry_for,
    rename_entry_active_entry_for,
    rename_folder_active_entries_for,
    resolve_entry_lora,
    resolve_list_owner,
    save_active_map_for,
    save_library_meta,
    save_lora_profiles,
    set_entries_active,
    set_entries_active_for,
    set_lora_binding,
    set_lora_source,
    update_lora_profile_fields,
)
from backend.lora_deps import (
    apply_lora_candidate,
    compute_lora_binding_rows,
    compute_lora_dependency_status,
    scan_library_lora_dependencies,
)
from backend.prompt_builder import (
    collect_active_library_loras,
    find_entries_without_binding,
)

OLD = "Old\\a.safetensors"
NEW = "New\\a.safetensors"
OTHER = "Other\\b.safetensors"


def write_entry(data_dir, category, name, text="tags"):
    folder = os.path.join(data_dir, category)
    os.makedirs(folder, exist_ok=True)
    with open(os.path.join(folder, f"{name}.txt"), "w", encoding="utf-8") as f:
        f.write(text)


def write_json(path, data):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


class Case(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        init_folders(self.d, CATEGORIES)
        self.addCleanup(shutil.rmtree, self.d, ignore_errors=True)

    def entry(self, category, name, **meta):
        write_entry(self.d, category, name)
        if meta:
            save_library_meta(self.d, category, name, **meta)

    def profile(self, name="Anima"):
        return add_lora_profile(self.d, name)["id"]

    def set_source(self, pid, source):
        return set_lora_source(self.d, pid, source)


# ============================================================
#                    _lora_profiles.json shape
# ============================================================
class TestLegacyFile(Case):
    def test_legacy_dict_file_loads_and_round_trips_unchanged(self):
        write_json(lora_profiles_path(self.d),
                   {"profiles": [{"id": "a1", "name": "Anima"}]})
        with open(lora_profiles_path(self.d), encoding="utf-8") as f:
            before = f.read()
        self.assertEqual(load_lora_profiles(self.d), [{"id": "a1", "name": "Anima"}])
        preset = get_model_preset(self.d, "a1")
        self.assertEqual(preset["diffusion_model"], "")
        self.assertEqual(preset["clip"], "")
        self.assertEqual(preset["vae"], "")
        self.assertIsNone(preset["steps"])
        self.assertIsNone(preset["cfg"])
        self.assertEqual(preset["lora_source"], LORA_SOURCE_OWN)
        self.assertEqual(preset["list_owner"], "a1")
        save_lora_profiles(self.d, load_lora_profiles(self.d))
        with open(lora_profiles_path(self.d), encoding="utf-8") as f:
            after = f.read()
        self.assertEqual(before, after)

    def test_bare_list_file_still_loads(self):
        write_json(lora_profiles_path(self.d), [{"id": "a1", "name": "Anima"}])
        self.assertEqual(load_lora_profiles(self.d), [{"id": "a1", "name": "Anima"}])
        self.assertEqual(get_model_preset(self.d, "a1")["name"], "Anima")

    def test_default_preset_is_empty_without_a_file(self):
        preset = get_model_preset(self.d)
        self.assertIsNone(preset["id"])
        self.assertTrue(preset["is_default"])
        self.assertEqual(preset["name"], LORA_PROFILE_DEFAULT_NAME)
        self.assertIsNone(preset["steps"])
        self.assertIsNone(preset["list_owner"])

    def test_reading_never_creates_files(self):
        get_model_preset(self.d)
        get_model_preset(self.d, None)
        resolve_list_owner(self.d, None)
        self.assertFalse(os.path.exists(lora_profiles_path(self.d)))
        self.assertFalse(os.path.exists(owner_active_map_path(self.d, "a1")))


class TestPresetFields(Case):
    def test_model_fields_round_trip(self):
        pid = self.profile()
        preset = update_lora_profile_fields(
            self.d, pid, diffusion_model="FLUX\\dev.safetensors",
            clip="t5.safetensors", vae="ae.safetensors", steps=8, cfg=1.5)
        self.assertEqual(preset["diffusion_model"], "FLUX\\dev.safetensors")
        self.assertEqual(preset["clip"], "t5.safetensors")
        self.assertEqual(preset["vae"], "ae.safetensors")
        self.assertEqual(preset["steps"], 8)
        self.assertEqual(preset["cfg"], 1.5)
        reloaded = get_model_preset(self.d, pid)
        self.assertEqual(reloaded["diffusion_model"], "FLUX\\dev.safetensors")
        self.assertEqual(reloaded["steps"], 8)
        self.assertEqual(reloaded["cfg"], 1.5)

    def test_default_preset_fields_round_trip(self):
        update_lora_profile_fields(
            self.d, None, diffusion_model="d.safetensors", steps=20, cfg=7.25)
        preset = get_model_preset(self.d)
        self.assertEqual(preset["diffusion_model"], "d.safetensors")
        self.assertEqual(preset["steps"], 20)
        self.assertEqual(preset["cfg"], 7.25)
        with open(lora_profiles_path(self.d), encoding="utf-8") as f:
            raw = json.load(f)
        self.assertEqual(raw["default"]["diffusion_model"], "d.safetensors")
        self.assertEqual(raw["profiles"], [])

    def test_default_cannot_have_a_source(self):
        with self.assertRaises(LoraProfileError):
            update_lora_profile_fields(self.d, None, lora_source="default")

    def test_clearing_a_field(self):
        pid = self.profile()
        update_lora_profile_fields(self.d, pid, steps=8, cfg=2.0)
        preset = update_lora_profile_fields(
            self.d, pid, diffusion_model="", steps=None, cfg=None)
        self.assertEqual(preset["diffusion_model"], "")
        self.assertIsNone(preset["steps"])
        self.assertIsNone(preset["cfg"])

    def test_unknown_keys_are_preserved(self):
        write_json(lora_profiles_path(self.d), {
            "schema_version": 2,
            "profiles": [{"id": "a1", "name": "Anima", "sampler": "euler"}],
        })
        update_lora_profile_fields(self.d, "a1", steps=4)
        with open(lora_profiles_path(self.d), encoding="utf-8") as f:
            raw = json.load(f)
        self.assertEqual(raw["schema_version"], 2)
        self.assertEqual(raw["profiles"][0]["sampler"], "euler")
        self.assertEqual(raw["profiles"][0]["steps"], 4)

    def test_garbage_values_are_tolerated(self):
        write_json(lora_profiles_path(self.d), {
            "profiles": [{
                "id": "a1", "name": "Anima",
                "diffusion_model": 5, "clip": ["x"], "vae": None,
                "steps": "8", "cfg": "2.5",
                "lora_source": 7,
            }, {
                "id": "a2", "name": "Broken",
                "steps": 7.5, "cfg": "hard",
            }, {
                "id": "a3", "name": "Clamped",
                "steps": 999999, "cfg": -4,
            }, {
                "id": "a4", "name": "Boolean",
                "steps": True, "cfg": True,
            }, {
                "id": "a5", "name": "Zero", "steps": 0,
            }],
        })
        a1 = get_model_preset(self.d, "a1")
        self.assertEqual((a1["diffusion_model"], a1["clip"], a1["vae"]), ("", "", ""))
        self.assertEqual(a1["steps"], 8)
        self.assertEqual(a1["cfg"], 2.5)
        self.assertEqual(a1["lora_source"], LORA_SOURCE_OWN)
        a2 = get_model_preset(self.d, "a2")
        self.assertIsNone(a2["steps"])
        self.assertIsNone(a2["cfg"])
        a3 = get_model_preset(self.d, "a3")
        self.assertEqual(a3["steps"], MODEL_STEPS_MAX)
        self.assertEqual(a3["cfg"], 0.0)  # MODEL_CFG_MIN is 0.0
        self.assertLessEqual(a3["cfg"], MODEL_CFG_MAX)
        a4 = get_model_preset(self.d, "a4")
        self.assertIsNone(a4["steps"])
        self.assertIsNone(a4["cfg"])
        self.assertEqual(get_model_preset(self.d, "a5")["steps"], 1)

    def test_self_source_is_normalised_to_own(self):
        write_json(lora_profiles_path(self.d), {
            "profiles": [{"id": "a1", "name": "Anima", "lora_source": "a1"}],
        })
        preset = get_model_preset(self.d, "a1")
        self.assertEqual(preset["lora_source"], LORA_SOURCE_OWN)
        self.assertEqual(preset["list_owner"], "a1")

    def test_bad_rows_are_dropped_but_good_ones_kept(self):
        write_json(lora_profiles_path(self.d), {
            "profiles": [
                {"id": "", "name": "No id"},
                {"id": "a1", "name": ""},
                {"id": "a2", "name": "  Good  "},
                {"id": "a2", "name": "Duplicate id"},
                "not a dict",
            ],
        })
        self.assertEqual(load_lora_profiles(self.d),
                         [{"id": "a2", "name": "Good"}])

    def test_unknown_model_raises(self):
        with self.assertRaises(LoraProfileError):
            get_model_preset(self.d, "nope")
        with self.assertRaises(LoraProfileError):
            update_lora_profile_fields(self.d, "nope", steps=2)


# ============================================================
#                    Owner resolution / sources
# ============================================================
class TestOwnerResolution(Case):
    def test_own_default_and_shared(self):
        a = self.profile("A")
        b = self.profile("B")
        c = self.profile("C")
        self.set_source(b, LORA_SOURCE_DEFAULT)
        self.set_source(c, a)
        self.assertEqual(resolve_list_owner(self.d, a), a)
        self.assertIsNone(resolve_list_owner(self.d, b))
        self.assertEqual(resolve_list_owner(self.d, c), a)
        self.assertIsNone(resolve_list_owner(self.d, None))
        self.assertIsNone(resolve_list_owner(self.d, "unknown"))
        self.assertEqual(get_model_preset(self.d, c)["list_owner"], a)
        self.assertEqual(get_model_preset(self.d, c)["list_owner_name"], "A")

    def test_unknown_source_falls_back_to_default(self):
        a = self.profile("A")
        write_json(lora_profiles_path(self.d), {"profiles": [
            {"id": a, "name": "A", "lora_source": "ghost"},
        ]})
        self.assertIsNone(resolve_list_owner(self.d, a))

    def test_no_chains(self):
        a = self.profile("A")
        b = self.profile("B")
        c = self.profile("C")
        self.set_source(b, a)
        # Hand-edit a chain that set_lora_source would refuse.
        write_json(lora_profiles_path(self.d), {"profiles": [
            {"id": a, "name": "A"},
            {"id": b, "name": "B", "lora_source": a},
            {"id": c, "name": "C", "lora_source": b},
        ]})
        self.assertIsNone(resolve_list_owner(self.d, c))
        self.assertEqual(resolve_list_owner(self.d, b), a)

    def test_no_cycles(self):
        a = self.profile("A")
        b = self.profile("B")
        write_json(lora_profiles_path(self.d), {"profiles": [
            {"id": a, "name": "A", "lora_source": b},
            {"id": b, "name": "B", "lora_source": a},
        ]})
        self.assertIsNone(resolve_list_owner(self.d, a))
        self.assertIsNone(resolve_list_owner(self.d, b))

    def test_source_must_be_an_own_list(self):
        a = self.profile("A")
        b = self.profile("B")
        c = self.profile("C")
        self.set_source(b, LORA_SOURCE_DEFAULT)
        with self.assertRaises(LoraProfileError):
            self.set_source(c, b)
        with self.assertRaises(LoraProfileError):
            self.set_source(c, c)
        with self.assertRaises(LoraProfileError):
            self.set_source(a, "ghost")
        with self.assertRaises(LoraProfileError):
            self.set_source(None, LORA_SOURCE_DEFAULT)

    def test_dependents_block_leaving_own(self):
        a = self.profile("A")
        c = self.profile("C")
        self.set_source(c, a)
        with self.assertRaises(LoraProfileError) as ctx:
            self.set_source(a, LORA_SOURCE_DEFAULT)
        self.assertIn('"C"', str(ctx.exception))
        self.assertEqual(resolve_list_owner(self.d, c), a)

    def test_own_list_ids(self):
        a = self.profile("A")
        b = self.profile("B")
        self.set_source(b, LORA_SOURCE_DEFAULT)
        self.assertEqual(own_list_profile_ids(self.d), [a])

    def test_switching_away_keeps_dormant_data_and_switching_back_restores_it(self):
        a = self.profile("A")
        self.entry("characters", "Alice", loras={a: {"lora": NEW, "strength": 0.4}})
        set_entries_active_for(self.d, a, "characters", ["Alice"], False)
        summary = self.set_source(a, LORA_SOURCE_DEFAULT)
        self.assertEqual(summary["lora_source"], LORA_SOURCE_DEFAULT)
        self.assertIsNone(summary["list_owner"])
        self.assertEqual(summary["entries_with_bindings"], 1)
        self.assertEqual(summary["active_entries"], 1)
        # Dormant, but not deleted.
        self.assertEqual(get_lora_binding(
            load_library_meta(self.d, "characters", "Alice"), a), (NEW, 0.4))
        self.assertTrue(os.path.exists(owner_active_map_path(self.d, a)))
        # While shared, the active entry resolves through Default.
        self.assertEqual(collect_active_library_loras(
            self.d, [("characters", "Alice")], a), [])
        back = self.set_source(a, LORA_SOURCE_OWN)
        self.assertEqual(back["list_owner"], a)
        self.assertEqual(collect_active_library_loras(
            self.d, [("characters", "Alice")], a), [(NEW, 0.4)])
        owner_map = load_active_map_for(self.d, a)
        self.assertEqual(owner_map["characters"]["entries"]["Alice"],
                         ACTIVE_ENTRY_INACTIVE)


# ============================================================
#                    Delete / duplicate
# ============================================================
class TestDeleteProfile(Case):
    def test_delete_repoints_dependents_and_counts(self):
        a = self.profile("A")
        b = self.profile("B")
        self.set_source(b, a)
        self.entry("characters", "Alice", loras={a: {"lora": NEW, "strength": 1.0}})
        set_entries_active_for(self.d, a, "characters", ["Alice"], False)
        report = {}
        self.assertEqual(delete_lora_profile(self.d, a, report=report), 1)
        self.assertEqual(report["bindings"], 1)
        self.assertEqual(report["active_entries"], 1)
        self.assertEqual(report["dependents"], [{"id": b, "name": "B"}])
        self.assertEqual(get_model_preset(self.d, b)["lora_source"],
                         LORA_SOURCE_DEFAULT)
        self.assertFalse(os.path.exists(owner_active_map_path(self.d, a)))
        self.assertEqual(load_library_meta(self.d, "characters", "Alice")["loras"], {})
        self.assertNotIn(a, [p["id"] for p in load_lora_profiles(self.d)])

    def test_delete_unknown_raises(self):
        with self.assertRaises(LoraProfileError):
            delete_lora_profile(self.d, "nope")

    def test_other_models_fields_survive_delete(self):
        a = self.profile("A")
        b = self.profile("B")
        update_lora_profile_fields(self.d, b, steps=12, cfg=3.5)
        delete_lora_profile(self.d, a)
        preset = get_model_preset(self.d, b)
        self.assertEqual(preset["steps"], 12)
        self.assertEqual(preset["cfg"], 3.5)


class TestDuplicateProfile(Case):
    def test_fields_and_source_are_copied(self):
        a = self.profile("A")
        update_lora_profile_fields(
            self.d, a, diffusion_model="d.safetensors", steps=6, cfg=1.0)
        copy = duplicate_lora_profile(self.d, a)
        self.assertEqual(copy["name"], "A copy")
        preset = get_model_preset(self.d, copy["id"])
        self.assertEqual(preset["diffusion_model"], "d.safetensors")
        self.assertEqual(preset["steps"], 6)
        self.assertEqual(preset["cfg"], 1.0)
        self.assertEqual(preset["lora_source"], LORA_SOURCE_OWN)

    def test_shared_source_is_copied(self):
        a = self.profile("A")
        b = self.profile("B")
        self.set_source(b, a)
        copy = duplicate_lora_profile(self.d, b)
        self.assertEqual(get_model_preset(self.d, copy["id"])["list_owner"], a)

    def test_copy_has_no_bindings_or_active_state(self):
        a = self.profile("A")
        self.entry("characters", "Alice", loras={a: {"lora": NEW, "strength": 1.0}})
        set_entries_active_for(self.d, a, "characters", ["Alice"], False)
        copy = duplicate_lora_profile(self.d, a)
        self.assertFalse(os.path.exists(owner_active_map_path(self.d, copy["id"])))
        self.assertEqual(lora_profile_binding_entries(self.d, copy["id"]), [])
        self.assertEqual(len(lora_profile_binding_entries(self.d, a)), 1)

    def test_names_are_unique_and_limit_is_enforced(self):
        a = self.profile("A")
        first = duplicate_lora_profile(self.d, a)
        second = duplicate_lora_profile(self.d, a)
        self.assertEqual(first["name"], "A copy")
        self.assertEqual(second["name"], "A copy 2")
        # Session 85 (D69): the cap is a sanity bound (99), so fill to it.
        for i in range(MAX_LORA_PROFILES - 3):
            self.profile(f"Filler{i}")
        with self.assertRaises(LoraProfileError):
            duplicate_lora_profile(self.d, a)


# ============================================================
#                Per-owner Active maps / D21
# ============================================================
class TestDefaultMapUnchanged(Case):
    def test_default_map_loads_and_saves_as_before(self):
        path = owner_active_map_path(self.d, None)
        self.assertTrue(path.endswith("_active.json"))
        active_map = load_active_map(path)
        set_entries_active(active_map, path, "characters", ["Bob"], False)
        with open(path, encoding="utf-8") as f:
            raw = json.load(f)
        self.assertEqual(raw, {"characters": {"entries": ["Bob"], "folders": []}})
        self.assertEqual(load_active_map_for(self.d, None), load_active_map(path))
        self.assertFalse(is_entry_active_for(
            self.d, None, load_active_map(path), {}, "characters", "Bob"))
        self.assertTrue(is_entry_active(load_active_map(path), {}, "characters", "Bob")
                        is False)

    def test_set_entries_active_for_default_writes_the_old_shape(self):
        self.entry("characters", "Bob")
        set_entries_active_for(self.d, None, "characters", ["Bob"], False)
        with open(owner_active_map_path(self.d, None), encoding="utf-8") as f:
            raw = json.load(f)
        self.assertEqual(raw, {"characters": {"entries": ["Bob"], "folders": []}})
        # Session 85 (D70): Mark Active now writes an explicit override,
        # so the entry stays Active even if its folder is made Inactive.
        set_entries_active_for(self.d, None, "characters", ["Bob"], True)
        with open(owner_active_map_path(self.d, None), encoding="utf-8") as f:
            self.assertEqual(json.load(f), {
                "characters": {"entries": [], "folders": [],
                               "active_entries": ["Bob"]}})


class TestOwnerMapShape(Case):
    def test_three_valued_round_trip_and_file_removal(self):
        a = self.profile("A")
        set_entries_active_for(self.d, a, "characters", ["Inactive"], False)
        set_entries_active_for(self.d, a, "characters", ["Active"], True)
        active_map = load_active_map_for(self.d, a)
        self.assertEqual(active_map["characters"]["entries"],
                         {"Inactive": ACTIVE_ENTRY_INACTIVE,
                          "Active": ACTIVE_ENTRY_ACTIVE})
        path = owner_active_map_path(self.d, a)
        self.assertTrue(path.endswith(f"_active_{a}.json"))
        # Clearing both explicit states removes the file again.
        save_active_map_for(self.d, a, {})
        self.assertFalse(os.path.exists(path))

    def test_garbage_owner_file_is_tolerated(self):
        a = self.profile("A")
        write_json(owner_active_map_path(self.d, a), {
            "characters": {"entries": {"Good": "inactive", "Bad": "maybe",
                                       "Numeric": 5},
                           "folders": ["Hidden", 7]},
            "broken": "not a dict",
        })
        active_map = load_active_map_for(self.d, a)
        self.assertEqual(active_map["characters"]["entries"],
                         {"Good": ACTIVE_ENTRY_INACTIVE})
        self.assertEqual(active_map["characters"]["folders"], {"Hidden"})

    def test_owner_toggle_writes_explicit_state(self):
        a = self.profile("A")
        self.entry("characters", "Alice")
        set_entries_active_for(self.d, a, "characters", ["Alice"], False)
        self.assertFalse(is_entry_active_for(
            self.d, a, load_active_map_for(self.d, a), {}, "characters", "Alice"))
        set_entries_active_for(self.d, a, "characters", ["Alice"], True)
        self.assertTrue(is_entry_active_for(
            self.d, a, load_active_map_for(self.d, a), {}, "characters", "Alice"))


class TestAutoRule(Case):
    def setUp(self):
        super().setUp()
        self.p = self.profile("P")
        self.q = self.profile("Q")
        self.entry("characters", "NoLora")
        self.entry("characters", "Elsewhere",
                   loras={self.q: {"lora": OTHER, "strength": 1.0}})
        self.entry("characters", "Here",
                   loras={self.p: {"lora": NEW, "strength": 1.0}})
        self.entry("characters", "Both",
                   loras={self.p: {"lora": NEW, "strength": 1.0},
                          self.q: {"lora": OTHER, "strength": 1.0}})
        self.entry("characters", "DefaultOnly", lora=OLD)
        self.entry("tools", "Fixer")
        self.entry("styles", "Painterly")

    def active(self, name, owner=None, category="characters"):
        owner = self.p if owner is None else owner
        return is_entry_active_for(
            self.d, owner, load_active_map_for(self.d, owner), {},
            category, name)

    def test_auto_rule_matrix(self):
        self.assertTrue(self.active("NoLora"))       # no LoRA anywhere
        self.assertFalse(self.active("Elsewhere"))   # only another list
        self.assertTrue(self.active("Here"))         # this list
        self.assertTrue(self.active("Both"))         # this list wins
        self.assertFalse(self.active("DefaultOnly"))  # Default is another list
        self.assertTrue(self.active("Fixer", category="tools"))        # no LoRA anywhere

    def test_styles_and_scenarios_are_never_auto_inactive(self):
        self.assertTrue(is_entry_active_for(
            self.d, self.p, load_active_map_for(self.d, self.p), {},
            "styles", "Painterly"))

    def test_explicit_states_win_over_auto(self):
        set_entries_active_for(self.d, self.p, "characters", ["Elsewhere"], True)
        set_entries_active_for(self.d, self.p, "characters", ["NoLora"], False)
        self.assertTrue(self.active("Elsewhere"))
        self.assertFalse(self.active("NoLora"))

    def test_inactive_folder_wins(self):
        folder_maps = {"characters": {"Here": "Hidden"}}
        active_map = load_active_map_for(self.d, self.p)
        save_active_map_for(self.d, self.p, active_map)
        active_map = load_active_map_for(self.d, self.p)
        active_map.setdefault("characters", {"entries": {}, "folders": set()})
        active_map["characters"]["folders"].add("Hidden")
        save_active_map_for(self.d, self.p, active_map)
        self.assertFalse(is_entry_active_for(
            self.d, self.p, load_active_map_for(self.d, self.p), folder_maps,
            "characters", "Here"))

    def test_variation_inherits_parent_binding_for_the_auto_rule(self):
        self.entry("characters", "ParentHere",
                   loras={self.p: {"lora": NEW, "strength": 1.0}})
        v_here = create_character_variation(self.d, "ParentHere", label="Red")
        self.assertTrue(self.active(v_here))
        self.entry("characters", "ParentElsewhere",
                   loras={self.q: {"lora": OTHER, "strength": 1.0}})
        v_elsewhere = create_character_variation(
            self.d, "ParentElsewhere", label="Blue")
        self.assertFalse(self.active(v_elsewhere))

    def test_default_context_is_unchanged(self):
        for name in ("NoLora", "Elsewhere", "Here", "Both", "DefaultOnly"):
            self.assertTrue(is_entry_active_for(
                self.d, None, load_active_map_for(self.d, None), {},
                "characters", name))

    def test_get_active_file_list_uses_the_owner_map(self):
        owner_map = load_active_map_for(self.d, self.p)
        names = get_active_file_list(
            self.d, "characters", {}, owner_map, owner_id=self.p)
        self.assertIn("Here", names)
        self.assertIn("NoLora", names)
        self.assertNotIn("Elsewhere", names)
        self.assertNotIn("DefaultOnly", names)
        default_names = get_active_file_list(
            self.d, "characters", {}, load_active_map_for(self.d, None))
        self.assertIn("Elsewhere", default_names)


class TestWakeOnce(Case):
    def test_wake_once_writes_explicit_active(self):
        p = self.profile("P")
        q = self.profile("Q")
        self.entry("characters", "Alice",
                   loras={q: {"lora": OTHER, "strength": 1.0}})
        self.assertFalse(is_entry_active_for(
            self.d, p, load_active_map_for(self.d, p), {}, "characters", "Alice"))
        set_lora_binding(self.d, "characters", "Alice", p, NEW, 0.7)
        self.assertTrue(is_entry_active_for(
            self.d, p, load_active_map_for(self.d, p), {}, "characters", "Alice"))
        self.assertEqual(
            load_active_map_for(self.d, p)["characters"]["entries"]["Alice"],
            ACTIVE_ENTRY_ACTIVE)
        # Already explicit -> the helper is a no-op from now on.
        self.assertFalse(note_lora_assigned(self.d, p, "characters", "Alice"))

    def test_explicit_inactive_survives_reassign(self):
        p = self.profile("P")
        self.entry("characters", "Alice")
        set_entries_active_for(self.d, p, "characters", ["Alice"], False)
        set_lora_binding(self.d, "characters", "Alice", p, NEW, 1.0)
        self.assertFalse(is_entry_active_for(
            self.d, p, load_active_map_for(self.d, p), {}, "characters", "Alice"))
        self.assertEqual(
            load_active_map_for(self.d, p)["characters"]["entries"]["Alice"],
            ACTIVE_ENTRY_INACTIVE)

    def test_explicit_active_is_not_rewritten(self):
        p = self.profile("P")
        self.entry("characters", "Alice")
        set_entries_active_for(self.d, p, "characters", ["Alice"], True)
        self.assertFalse(note_lora_assigned(self.d, p, "characters", "Alice"))

    def test_default_has_no_auto_rule(self):
        self.entry("characters", "Alice")
        set_lora_binding(self.d, "characters", "Alice", None, OLD, 1.0)
        self.assertFalse(os.path.exists(owner_active_map_path(self.d, "any")))
        self.assertFalse(note_lora_assigned(self.d, None, "characters", "Alice"))
        self.assertFalse(os.path.exists(owner_active_map_path(self.d, "any")))

    def test_wake_through_shared_model_resolves_to_owner(self):
        p = self.profile("P")
        shared = self.profile("Shared")
        self.set_source(shared, p)
        self.entry("characters", "Alice")
        self.assertTrue(note_lora_assigned(self.d, shared, "characters", "Alice"))
        self.assertEqual(
            load_active_map_for(self.d, p)["characters"]["entries"]["Alice"],
            ACTIVE_ENTRY_ACTIVE)
        self.assertFalse(os.path.exists(owner_active_map_path(self.d, shared)))


class TestCarryOver(Case):
    def test_rename_remove_folder_rename_delete(self):
        p = self.profile("P")
        self.entry("characters", "Alice")
        set_entries_active_for(self.d, p, "characters", ["Alice"], False)
        active_map = load_active_map_for(self.d, p)
        active_map.setdefault("characters", {"entries": {}, "folders": set()})
        active_map["characters"]["folders"].update({"Group", "Group/Nested"})
        save_active_map_for(self.d, p, active_map)

        rename_entry_active_entry_for(self.d, p, "characters", "Alice", "Bobby")
        active_map = load_active_map_for(self.d, p)
        self.assertEqual(active_map["characters"]["entries"],
                         {"Bobby": ACTIVE_ENTRY_INACTIVE})
        remove_entry_active_entry_for(self.d, p, "characters", "Bobby")
        self.assertEqual(load_active_map_for(self.d, p)["characters"]["entries"], {})

        rename_folder_active_entries_for(self.d, p, "characters", "Group", "Renamed")
        active_map = load_active_map_for(self.d, p)
        self.assertEqual(active_map["characters"]["folders"],
                         {"Renamed", "Renamed/Nested"})
        delete_folder_active_entries_for(self.d, p, "characters", "Renamed")
        leftover = load_active_map_for(self.d, p).get("characters") or {}
        self.assertEqual(leftover.get("folders", set()), set())

    def test_duplicate_copy_follows_the_auto_rule(self):
        p = self.profile("P")
        q = self.profile("Q")
        self.entry("characters", "Alice",
                   loras={p: {"lora": NEW, "strength": 1.0}})
        # The Library duplicate copies the sidecar under a new name.
        self.entry("characters", "Alice_copy",
                   loras={p: {"lora": NEW, "strength": 1.0}})
        self.entry("characters", "Other_copy",
                   loras={q: {"lora": OTHER, "strength": 1.0}})
        self.assertTrue(is_entry_active_for(
            self.d, p, load_active_map_for(self.d, p), {}, "characters",
            "Alice_copy"))
        self.assertFalse(is_entry_active_for(
            self.d, p, load_active_map_for(self.d, p), {}, "characters",
            "Other_copy"))

    def test_default_wrappers_still_work(self):
        rename_entry_active_entry_for(self.d, None, "characters", "A", "B")
        self.entry("characters", "A")
        set_entries_active_for(self.d, None, "characters", ["A"], False)
        rename_entry_active_entry_for(self.d, None, "characters", "A", "B")
        self.assertFalse(is_entry_active(
            load_active_map(owner_active_map_path(self.d, None)), {}, "characters", "B"))


# ============================================================
#                 Builder helpers / dependency scan
# ============================================================
class TestBuilderOwnerResolution(Case):
    def test_shared_model_uses_the_owners_bindings(self):
        p = self.profile("P")
        shared = self.profile("Shared")
        self.set_source(shared, p)
        self.entry("characters", "Alice",
                   loras={p: {"lora": NEW, "strength": 0.5}})
        self.assertEqual(
            collect_active_library_loras(self.d, [("characters", "Alice")], shared),
            [(NEW, 0.5)])

    def test_default_shared_model_uses_default_bindings(self):
        shared = self.profile("Shared")
        self.set_source(shared, LORA_SOURCE_DEFAULT)
        self.entry("characters", "Alice", lora=OLD, lora_strength=0.3)
        self.assertEqual(
            collect_active_library_loras(self.d, [("characters", "Alice")], shared),
            [(OLD, 0.3)])

    def test_shared_model_never_triggers_the_gap_warning(self):
        p = self.profile("P")
        shared = self.profile("Shared")
        self.set_source(shared, LORA_SOURCE_DEFAULT)
        self.entry("characters", "Alice", lora=OLD)
        self.assertEqual(
            find_entries_without_binding(self.d, [("characters", "Alice")], shared),
            [])

    def test_own_model_still_reports_a_gap(self):
        p = self.profile("P")
        self.entry("characters", "Alice", lora=OLD)
        self.assertEqual(
            find_entries_without_binding(self.d, [("characters", "Alice")], p),
            [("characters", "Alice")])

    def test_dormant_bindings_do_not_count_as_a_gap_source(self):
        p = self.profile("P")
        dormant = self.profile("Dormant")
        self.set_source(dormant, LORA_SOURCE_DEFAULT)
        self.entry("characters", "DormantCopy",
                   loras={dormant: {"lora": OTHER, "strength": 1.0}})
        self.assertEqual(
            find_entries_without_binding(
                self.d, [("characters", "DormantCopy")], p), [])
        self.entry("characters", "DefaultEntry", lora=OLD)
        self.assertEqual(
            find_entries_without_binding(
                self.d, [("characters", "DefaultEntry")], p),
            [("characters", "DefaultEntry")])


class TestDependencyScanInUseOnly(Case):
    def setUp(self):
        super().setUp()
        self.p = self.profile("P")
        self.dormant = self.profile("Dormant")
        self.set_source(self.dormant, LORA_SOURCE_DEFAULT)
        self.entry("characters", "Active",
                   loras={self.p: {"lora": "Gone\\a.safetensors", "strength": 1.0}})
        self.entry("characters", "Sleeping",
                   loras={self.dormant: {"lora": "Gone\\b.safetensors",
                                         "strength": 1.0}})

    def test_scan_ignores_dormant_bindings(self):
        count, missing = scan_library_lora_dependencies(self.d, CATEGORIES, [])
        self.assertEqual(count, 2)
        self.assertEqual(missing, {"Gone\\a.safetensors": [("characters", "Active")]})

    def test_status_ignores_dormant_bindings(self):
        status = compute_lora_dependency_status(self.d, CATEGORIES, [])
        self.assertEqual(status.get(("characters", "Active")), "missing")
        self.assertNotIn(("characters", "Sleeping"), status)

    def test_rows_name_the_list_owner(self):
        rows = compute_lora_binding_rows(self.d, CATEGORIES, [])
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["model"], "P")
        self.assertEqual(rows[0]["profile_id"], self.p)

    def test_apply_wakes_the_entry_once(self):
        self.assertEqual(apply_lora_candidate(
            self.d, "Gone\\a.safetensors", NEW, [("characters", "Active")]), 1)
        self.assertEqual(
            load_active_map_for(self.d, self.p)["characters"]["entries"]["Active"],
            ACTIVE_ENTRY_ACTIVE)
        self.assertFalse(os.path.exists(owner_active_map_path(self.d, self.dormant)))

    def test_apply_keeps_an_explicit_inactive(self):
        set_entries_active_for(
            self.d, self.p, "characters", ["Active"], False)
        apply_lora_candidate(
            self.d, "Gone\\a.safetensors", NEW, [("characters", "Active")])
        self.assertEqual(
            load_active_map_for(self.d, self.p)["characters"]["entries"]["Active"],
            ACTIVE_ENTRY_INACTIVE)

    def test_apply_leaves_dormant_bindings_alone(self):
        # Same old path in an in-use and a dormant list.
        self.entry("characters", "Both",
                   loras={self.p: {"lora": "Gone\\a.safetensors", "strength": 1.0},
                          self.dormant: {"lora": "Gone\\a.safetensors",
                                         "strength": 1.0}})
        self.assertEqual(apply_lora_candidate(
            self.d, "Gone\\a.safetensors", NEW, [("characters", "Both")]), 1)
        meta = load_library_meta(self.d, "characters", "Both")
        self.assertEqual(meta["loras"][self.p]["lora"], NEW)
        self.assertEqual(meta["loras"][self.dormant]["lora"], "Gone\\a.safetensors")


# ============================================================
#                    Import / export
# ============================================================
class TestImportMerge(Case):
    def setUp(self):
        super().setUp()
        self.src = tempfile.mkdtemp()
        init_folders(self.src, CATEGORIES)
        self.addCleanup(shutil.rmtree, self.src, ignore_errors=True)
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)

    def do_import(self, report=None):
        zip_path = os.path.join(self.tmp, "lib.zip")
        export_library(self.src, zip_path)
        extracted = os.path.join(self.tmp, "extracted")
        extract_library_zip(zip_path, extracted)
        folders_file = os.path.join(self.d, "_folders.json")
        return merge_imported_library(
            self.d, extracted, CATEGORIES, {}, folders_file, report=report)

    def test_new_model_fields_and_active_file_are_imported(self):
        write_entry(self.src, "characters", "Alice")
        add_lora_profile(self.src, "Anima")
        pid = load_lora_profiles(self.src)[0]["id"]
        save_library_meta(self.src, "characters", "Alice",
                          loras={pid: {"lora": NEW, "strength": 1.0}})
        update_lora_profile_fields(
            self.src, pid, diffusion_model="d.safetensors", steps=6, cfg=1.0)
        with open(owner_active_map_path(self.src, pid), "w", encoding="utf-8") as f:
            json.dump({"characters": {"entries": {"Alice": "inactive"},
                                      "folders": []}}, f)
        report = {}
        self.do_import(report)
        self.assertEqual(report["added_lora_profiles"],
                         [{"id": pid, "name": "Anima"}])
        preset = get_model_preset(self.d, pid)
        self.assertEqual(preset["diffusion_model"], "d.safetensors")
        self.assertEqual(preset["steps"], 6)
        self.assertTrue(os.path.exists(owner_active_map_path(self.d, pid)))
        self.assertEqual(
            load_active_map_for(self.d, pid)["characters"]["entries"]["Alice"],
            ACTIVE_ENTRY_INACTIVE)

    def test_existing_id_keeps_local_fields(self):
        add_lora_profile(self.d, "Local")
        local_id = load_lora_profiles(self.d)[0]["id"]
        update_lora_profile_fields(self.d, local_id, steps=20, cfg=7.0)
        write_entry(self.src, "characters", "Alice")
        save_library_meta(self.src, "characters", "Alice",
                          loras={local_id: {"lora": NEW, "strength": 1.0}})
        write_json(lora_profiles_path(self.src), {"profiles": [
            {"id": local_id, "name": "Imported", "steps": 2, "cfg": 1.0},
        ]})
        self.do_import()
        self.assertEqual(load_lora_profiles(self.d),
                         [{"id": local_id, "name": "Local"}])
        preset = get_model_preset(self.d, local_id)
        self.assertEqual(preset["steps"], 20)
        self.assertEqual(preset["cfg"], 7.0)

    def test_unknown_source_falls_back_to_default(self):
        write_entry(self.src, "characters", "Alice")
        save_library_meta(self.src, "characters", "Alice",
                          loras={"zz2222": {"lora": NEW, "strength": 1.0}})
        write_json(lora_profiles_path(self.src), {"profiles": [
            {"id": "zz2222", "name": "Finetune", "lora_source": "ghost"},
        ]})
        self.do_import()
        self.assertEqual(get_model_preset(self.d, "zz2222")["lora_source"],
                         LORA_SOURCE_DEFAULT)

    def test_imported_default_preset_is_adopted_only_when_empty(self):
        write_entry(self.src, "characters", "Alice")
        save_library_meta(self.src, "characters", "Alice", lora=OLD)
        update_lora_profile_fields(self.src, None, diffusion_model="d.safetensors")
        self.do_import()
        self.assertEqual(get_model_preset(self.d)["diffusion_model"], "d.safetensors")

    def test_local_default_preset_wins(self):
        write_entry(self.src, "characters", "Alice")
        save_library_meta(self.src, "characters", "Alice", lora=OLD)
        update_lora_profile_fields(self.src, None, diffusion_model="imported.safetensors")
        update_lora_profile_fields(self.d, None, diffusion_model="local.safetensors")
        self.do_import()
        self.assertEqual(get_model_preset(self.d)["diffusion_model"], "local.safetensors")

    def test_import_without_models_still_leaves_no_file(self):
        write_entry(self.src, "characters", "Alice")
        save_library_meta(self.src, "characters", "Alice", lora=OLD)
        self.do_import()
        self.assertFalse(os.path.exists(lora_profiles_path(self.d)))


if __name__ == "__main__":
    unittest.main()
