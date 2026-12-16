"""Session 65 tests: LoRA profiles, backend only (no Qt).

An entry keeps its original `lora` / `lora_strength` as the implicit
DEFAULT profile; extra base-model profiles live in the sidecar's
additive `loras` key, keyed by stable profile ids stored in
`_lora_profiles.json`. Resolution is strict (no fallback to Default) and
variations resolve per profile (own binding, else the parent's).

Covers: sidecar round-trip / tolerance / preserve-on-omit through every
writer, the profile list (limits, validation, rename, delete+prune),
binding helpers, per-profile resolution incl. variations, auto-fill input
and the missing-binding list, the dependency check (scan, status, rows,
apply) and import-by-id, plus the `video_ext` regression in
`apply_lora_candidate`.

    python -m unittest tests.test_lora_profiles_session65 -v
"""
import json
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from backend.constants import CATEGORIES, MAX_LORA_PROFILES
from backend.file_manager import (
    LoraProfileError,
    add_lora_profile,
    create_character_variation,
    delete_lora_profile,
    duplicate_character_variation,
    export_library,
    extract_library_zip,
    get_lora_binding,
    get_model_preset,
    init_folders,
    list_lora_bindings,
    load_library_meta,
    load_lora_profiles,
    lora_profile_binding_entries,
    lora_profiles_path,
    merge_imported_library,
    new_lora_profile_id,
    rename_library_meta,
    rename_lora_profile,
    resolve_entry_lora,
    save_library_meta,
    save_lora_profiles,
    set_lora_binding,
    update_library_meta,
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


def write_entry(data_dir, category, name, text="tags"):
    folder = os.path.join(data_dir, category)
    os.makedirs(folder, exist_ok=True)
    with open(os.path.join(folder, f"{name}.txt"), "w", encoding="utf-8") as f:
        f.write(text)


def sidecar_json(data_dir, category, name):
    path = os.path.join(data_dir, category, f"{name}.meta.json")
    with open(path, encoding="utf-8") as f:
        return json.load(f)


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


class TestSidecar(Case):
    def test_legacy_sidecar_loads_with_empty_loras(self):
        self.entry("characters", "Alice", lora=OLD, lora_strength=0.7)
        meta = load_library_meta(self.d, "characters", "Alice")
        self.assertEqual(meta["loras"], {})
        self.assertEqual((meta["lora"], meta["lora_strength"]), (OLD, 0.7))

    def test_entry_without_sidecar_has_empty_loras(self):
        self.entry("characters", "Alice")
        self.assertEqual(load_library_meta(self.d, "characters", "Alice")["loras"], {})

    def test_no_loras_key_written_when_unused(self):
        self.entry("characters", "Alice", lora=OLD)
        self.assertNotIn("loras", sidecar_json(self.d, "characters", "Alice"))

    def test_round_trip(self):
        self.entry("characters", "Alice", lora=OLD,
                   loras={"p1": {"lora": NEW, "strength": 0.5}})
        meta = load_library_meta(self.d, "characters", "Alice")
        self.assertEqual(meta["loras"], {"p1": {"lora": NEW, "strength": 0.5}})
        self.assertEqual(meta["lora"], OLD)

    def test_garbage_is_tolerated(self):
        self.entry("characters", "Alice")
        path = os.path.join(self.d, "characters", "Alice.meta.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"lora": OLD, "loras": {
                "ok": {"lora": NEW, "strength": "0.25"},
                "badstrength": {"lora": NEW, "strength": "x"},
                "nanstrength": {"lora": NEW, "strength": float("nan")},
                "": {"lora": NEW},
                "nopath": {"strength": 1.0},
                "notdict": "zzz",
                "blankpath": {"lora": "   "},
                "numpath": {"lora": 5},
            }}, f)
        loras = load_library_meta(self.d, "characters", "Alice")["loras"]
        self.assertEqual(sorted(loras), ["badstrength", "nanstrength", "ok"])
        self.assertEqual(loras["ok"]["strength"], 0.25)
        self.assertEqual(loras["badstrength"]["strength"], 1.0)
        self.assertEqual(loras["nanstrength"]["strength"], 1.0)

    def test_non_dict_loras_value_is_ignored(self):
        self.entry("characters", "Alice")
        path = os.path.join(self.d, "characters", "Alice.meta.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"lora": OLD, "loras": ["x"]}, f)
        self.assertEqual(load_library_meta(self.d, "characters", "Alice")["loras"], {})

    def test_sidecar_with_only_loras_survives(self):
        self.entry("characters", "Alice", loras={"p1": {"lora": NEW, "strength": 1.0}})
        self.assertTrue(os.path.exists(
            os.path.join(self.d, "characters", "Alice.meta.json")))

    def test_clearing_everything_removes_the_sidecar(self):
        self.entry("characters", "Alice", loras={"p1": {"lora": NEW, "strength": 1.0}})
        save_library_meta(self.d, "characters", "Alice", loras={})
        self.assertFalse(os.path.exists(
            os.path.join(self.d, "characters", "Alice.meta.json")))

    def test_none_clears_loras(self):
        self.entry("characters", "Alice", lora=OLD,
                   loras={"p1": {"lora": NEW, "strength": 1.0}})
        save_library_meta(self.d, "characters", "Alice", lora=OLD, loras=None)
        self.assertEqual(load_library_meta(self.d, "characters", "Alice")["loras"], {})


class TestPreserveOnOmit(Case):
    """Every writer that does not know about `loras` must keep them."""
    LORAS = {"p1": {"lora": NEW, "strength": 0.4}}

    def setUp(self):
        super().setUp()
        self.entry("characters", "Alice", lora=OLD, loras=self.LORAS)

    def loras(self, name="Alice"):
        return load_library_meta(self.d, "characters", name)["loras"]

    def test_plain_save_without_loras(self):
        save_library_meta(self.d, "characters", "Alice", lora=OLD, lora_strength=0.9,
                          source_url="http://x", force_first=False, video_ext=None)
        self.assertEqual(self.loras(), self.LORAS)

    def test_save_that_clears_default_keeps_extra(self):
        save_library_meta(self.d, "characters", "Alice", lora=None)
        self.assertEqual(self.loras(), self.LORAS)

    def test_update_library_meta_other_field(self):
        update_library_meta(self.d, "characters", "Alice", display_alias="Al")
        self.assertEqual(self.loras(), self.LORAS)

    def test_update_library_meta_can_change_loras(self):
        update_library_meta(self.d, "characters", "Alice", loras={})
        self.assertEqual(self.loras(), {})

    def test_set_default_binding_keeps_extra(self):
        set_lora_binding(self.d, "characters", "Alice", None, NEW, 0.3)
        self.assertEqual(self.loras(), self.LORAS)
        meta = load_library_meta(self.d, "characters", "Alice")
        self.assertEqual((meta["lora"], meta["lora_strength"]), (NEW, 0.3))

    def test_rename_moves_loras_with_the_sidecar(self):
        write_entry(self.d, "characters", "Bob")
        rename_library_meta(self.d, "characters", "Alice", "Bob")
        self.assertEqual(self.loras("Bob"), self.LORAS)

    def test_duplicate_variation_carries_loras(self):
        v = create_character_variation(self.d, "Alice", label="Red")
        set_lora_binding(self.d, "characters", v, "p2", NEW, 0.8)
        copy = duplicate_character_variation(self.d, v)
        self.assertEqual(self.loras(copy), {"p2": {"lora": NEW, "strength": 0.8}})

    def test_create_variation_starts_without_own_loras(self):
        v = create_character_variation(self.d, "Alice", label="Red")
        self.assertEqual(self.loras(v), {})


class TestProfileList(Case):
    def test_empty_by_default_and_no_file(self):
        self.assertEqual(load_lora_profiles(self.d), [])
        self.assertFalse(os.path.exists(lora_profiles_path(self.d)))

    def test_add_returns_profile_and_persists(self):
        p = add_lora_profile(self.d, "  Anima   2.9b ")
        self.assertEqual(p["name"], "Anima 2.9b")
        self.assertEqual(load_lora_profiles(self.d), [p])

    def test_order_is_preserved(self):
        a = add_lora_profile(self.d, "B")
        b = add_lora_profile(self.d, "A")
        self.assertEqual([p["id"] for p in load_lora_profiles(self.d)], [a["id"], b["id"]])

    def test_ids_are_unique(self):
        ids = {add_lora_profile(self.d, f"M{i}")["id"] for i in range(MAX_LORA_PROFILES)}
        self.assertEqual(len(ids), MAX_LORA_PROFILES)

    def test_new_id_avoids_taken(self):
        self.assertNotIn("abc123", [new_lora_profile_id({"abc123"}) for _ in range(50)])

    def test_limit_is_ninety_nine(self):
        # Session 85 (D69): the cap is a sanity bound, not a product limit.
        self.assertEqual(MAX_LORA_PROFILES, 99)
        for i in range(MAX_LORA_PROFILES):
            add_lora_profile(self.d, f"M{i}")
        with self.assertRaises(LoraProfileError):
            add_lora_profile(self.d, "one too many")

    def test_empty_name_rejected(self):
        for bad in ("", "   ", None):
            with self.assertRaises(LoraProfileError):
                add_lora_profile(self.d, bad)

    def test_too_long_name_rejected(self):
        with self.assertRaises(LoraProfileError):
            add_lora_profile(self.d, "x" * 41)

    def test_duplicate_name_rejected_case_insensitive(self):
        add_lora_profile(self.d, "Anima")
        with self.assertRaises(LoraProfileError):
            add_lora_profile(self.d, " anima ")

    def test_default_display_name_is_reserved(self):
        with self.assertRaises(LoraProfileError):
            add_lora_profile(self.d, "default")
        with self.assertRaises(LoraProfileError):
            add_lora_profile(self.d, "Illustrious", default_name="illustrious")

    def test_rename_changes_name_only(self):
        pid = self.profile("Anima")
        self.entry("characters", "Alice", loras={pid: {"lora": NEW, "strength": 1.0}})
        before = sidecar_json(self.d, "characters", "Alice")
        rename_lora_profile(self.d, pid, "Anima 3")
        self.assertEqual(load_lora_profiles(self.d)[0]["name"], "Anima 3")
        self.assertEqual(sidecar_json(self.d, "characters", "Alice"), before)

    def test_rename_to_own_name_with_other_case_is_allowed(self):
        pid = self.profile("anima")
        rename_lora_profile(self.d, pid, "Anima")
        self.assertEqual(load_lora_profiles(self.d)[0]["name"], "Anima")

    def test_rename_to_other_profiles_name_rejected(self):
        self.profile("A")
        pid = self.profile("B")
        with self.assertRaises(LoraProfileError):
            rename_lora_profile(self.d, pid, "a")

    def test_rename_unknown_id(self):
        with self.assertRaises(LoraProfileError):
            rename_lora_profile(self.d, "nope", "X")

    def test_corrupt_file_reads_as_empty(self):
        with open(lora_profiles_path(self.d), "w", encoding="utf-8") as f:
            f.write("{not json")
        self.assertEqual(load_lora_profiles(self.d), [])

    def test_bare_list_and_bad_rows_are_tolerated(self):
        with open(lora_profiles_path(self.d), "w", encoding="utf-8") as f:
            json.dump([{"id": "a", "name": "A"}, {"id": "a", "name": "dup"},
                       {"id": "", "name": "x"}, {"id": "b", "name": " "},
                       "junk", {"id": "c", "name": "C"}], f)
        self.assertEqual([p["id"] for p in load_lora_profiles(self.d)], ["a", "c"])

    def test_saving_empty_list_removes_the_file(self):
        self.profile("A")
        save_lora_profiles(self.d, [])
        self.assertFalse(os.path.exists(lora_profiles_path(self.d)))


class TestDeleteProfile(Case):
    def test_delete_prunes_counts_and_preserves_other_fields(self):
        pid = self.profile("Anima")
        keep = self.profile("Other")
        self.entry("characters", "Alice", lora=OLD, video_ext=".mp4", display_alias="Al",
                   loras={pid: {"lora": NEW, "strength": 1.0},
                          keep: {"lora": OLD, "strength": 0.5}})
        self.entry("tools", "Fixer", loras={pid: {"lora": NEW, "strength": 1.0}})
        self.entry("styles", "Plain")
        self.assertEqual(len(lora_profile_binding_entries(self.d, pid)), 2)
        self.assertEqual(delete_lora_profile(self.d, pid), 2)
        meta = load_library_meta(self.d, "characters", "Alice")
        self.assertEqual(list(meta["loras"]), [keep])
        self.assertEqual((meta["video_ext"], meta["display_alias"], meta["lora"]),
                         (".mp4", "Al", OLD))
        self.assertFalse(os.path.exists(os.path.join(self.d, "tools", "Fixer.meta.json")))
        self.assertEqual([p["id"] for p in load_lora_profiles(self.d)], [keep])

    def test_delete_counts_canon_outfits(self):
        pid = self.profile("Anima")
        self.entry("outfits", "Alice_Canon_1", loras={pid: {"lora": NEW, "strength": 1.0}})
        self.assertEqual(delete_lora_profile(self.d, pid), 1)

    def test_delete_unknown_id(self):
        with self.assertRaises(LoraProfileError):
            delete_lora_profile(self.d, "nope")

    def test_delete_with_no_bindings(self):
        pid = self.profile("Anima")
        self.assertEqual(delete_lora_profile(self.d, pid), 0)
        self.assertEqual(load_lora_profiles(self.d), [])


class TestBindingHelpers(Case):
    def test_get_default_and_profile(self):
        meta = {"lora": OLD, "lora_strength": 0.6,
                "loras": {"p1": {"lora": NEW, "strength": 0.4}}}
        self.assertEqual(get_lora_binding(meta), (OLD, 0.6))
        self.assertEqual(get_lora_binding(meta, ""), (OLD, 0.6))
        self.assertEqual(get_lora_binding(meta, "p1"), (NEW, 0.4))

    def test_strict_no_fallback_either_way(self):
        only_default = {"lora": OLD, "lora_strength": 0.6, "loras": {}}
        only_extra = {"lora": None, "loras": {"p1": {"lora": NEW, "strength": 0.4}}}
        self.assertEqual(get_lora_binding(only_default, "p1"), (None, 1.0))
        self.assertEqual(get_lora_binding(only_extra), (None, 1.0))
        self.assertEqual(get_lora_binding(only_extra, "p2"), (None, 1.0))

    def test_list_bindings_order_and_known_filter(self):
        meta = {"lora": OLD, "lora_strength": 0.6,
                "loras": {"p1": {"lora": NEW, "strength": 0.4},
                          "gone": {"lora": "z", "strength": 1.0}}}
        self.assertEqual(list_lora_bindings(meta),
                         [(None, OLD, 0.6), ("p1", NEW, 0.4), ("gone", "z", 1.0)])
        self.assertEqual(list_lora_bindings(meta, {"p1"}),
                         [(None, OLD, 0.6), ("p1", NEW, 0.4)])

    def test_set_and_clear_profile_binding(self):
        self.entry("characters", "Alice", lora=OLD)
        set_lora_binding(self.d, "characters", "Alice", "p1", NEW, 0.9)
        meta = load_library_meta(self.d, "characters", "Alice")
        self.assertEqual(get_lora_binding(meta, "p1"), (NEW, 0.9))
        self.assertEqual(meta["lora"], OLD)
        set_lora_binding(self.d, "characters", "Alice", "p1", None)
        meta = load_library_meta(self.d, "characters", "Alice")
        self.assertEqual(meta["loras"], {})
        self.assertEqual(meta["lora"], OLD)

    def test_set_on_entry_without_sidecar(self):
        self.entry("tools", "Fixer")
        set_lora_binding(self.d, "tools", "Fixer", "p1", NEW, 1.0)
        self.assertEqual(
            get_lora_binding(load_library_meta(self.d, "tools", "Fixer"), "p1"), (NEW, 1.0))


class TestResolutionAndAutofill(Case):
    def setUp(self):
        super().setUp()
        self.p = self.profile("Anima")

    def test_default_resolution_matches_legacy_behavior(self):
        self.entry("characters", "Alice", lora=OLD, lora_strength=0.7)
        self.assertEqual(resolve_entry_lora(self.d, "characters", "Alice"), (OLD, 0.7))
        self.assertEqual(
            collect_active_library_loras(self.d, [("characters", "Alice")]), [(OLD, 0.7)])

    def test_profile_resolution_is_strict(self):
        self.entry("characters", "Alice", lora=OLD)
        self.assertEqual(resolve_entry_lora(self.d, "characters", "Alice", self.p), (None, 1.0))
        self.assertEqual(
            collect_active_library_loras(self.d, [("characters", "Alice")], self.p), [])

    def test_profile_binding_used_and_default_ignored(self):
        self.entry("characters", "Alice", lora=OLD,
                   loras={self.p: {"lora": NEW, "strength": 0.3}})
        self.assertEqual(
            collect_active_library_loras(self.d, [("characters", "Alice")], self.p),
            [(NEW, 0.3)])
        self.assertEqual(
            collect_active_library_loras(self.d, [("characters", "Alice")]), [(OLD, 1.0)])

    def test_dedup_first_mention_wins_per_profile(self):
        self.entry("characters", "A", loras={self.p: {"lora": NEW, "strength": 0.3}})
        self.entry("tools", "T", loras={self.p: {"lora": NEW, "strength": 0.9}})
        self.assertEqual(
            collect_active_library_loras(
                self.d, [("characters", "A"), ("tools", "T")], self.p), [(NEW, 0.3)])

    def test_variation_own_binding_wins(self):
        self.entry("characters", "Alice", loras={self.p: {"lora": "P.safetensors", "strength": 1.0}})
        v = create_character_variation(self.d, "Alice", label="Red")
        set_lora_binding(self.d, "characters", v, self.p, NEW, 0.5)
        self.assertEqual(
            collect_active_library_loras(self.d, [("characters", v)], self.p), [(NEW, 0.5)])

    def test_variation_inherits_parent_binding_per_profile(self):
        self.entry("characters", "Alice", lora=OLD,
                   loras={self.p: {"lora": "P.safetensors", "strength": 0.6}})
        v = create_character_variation(self.d, "Alice", label="Red")
        # The variation binds only Default; for the profile it still
        # inherits the parent's binding for THAT profile.
        set_lora_binding(self.d, "characters", v, None, NEW, 0.5)
        self.assertEqual(
            collect_active_library_loras(self.d, [("characters", v)], self.p),
            [("P.safetensors", 0.6)])
        self.assertEqual(
            collect_active_library_loras(self.d, [("characters", v)]), [(NEW, 0.5)])

    def test_siblings_do_not_leak(self):
        self.entry("characters", "Alice")
        v1 = create_character_variation(self.d, "Alice", label="A")
        v2 = create_character_variation(self.d, "Alice", label="B")
        set_lora_binding(self.d, "characters", v2, self.p, NEW, 1.0)
        self.assertEqual(
            collect_active_library_loras(self.d, [("characters", v1)], self.p), [])


class TestMissingBindingList(Case):
    def setUp(self):
        super().setUp()
        self.p = self.profile("Anima")
        self.q = self.profile("Other")

    def names(self, entries, pid):
        return find_entries_without_binding(self.d, entries, pid)

    def test_default_never_warns(self):
        self.entry("characters", "Alice", lora=OLD)
        self.assertEqual(self.names([("characters", "Alice")], None), [])
        self.assertEqual(self.names([("characters", "Alice")], ""), [])

    def test_entry_bound_only_in_default_is_reported(self):
        self.entry("characters", "Alice", lora=OLD)
        self.assertEqual(self.names([("characters", "Alice")], self.p), [("characters", "Alice")])

    def test_entry_bound_only_in_other_profile_is_reported(self):
        self.entry("tools", "Fixer", loras={self.q: {"lora": NEW, "strength": 1.0}})
        self.assertEqual(self.names([("tools", "Fixer")], self.p), [("tools", "Fixer")])

    def test_entry_with_no_binding_anywhere_is_not_reported(self):
        self.entry("styles", "Plain")
        self.entry("characters", "Bob")
        self.assertEqual(self.names([("styles", "Plain"), ("characters", "Bob")], self.p), [])

    def test_entry_bound_in_the_profile_is_not_reported(self):
        self.entry("characters", "Alice", lora=OLD,
                   loras={self.p: {"lora": NEW, "strength": 1.0}})
        self.assertEqual(self.names([("characters", "Alice")], self.p), [])

    def test_variation_counts_through_its_parent(self):
        self.entry("characters", "Alice", lora=OLD)
        v = create_character_variation(self.d, "Alice", label="Red")
        self.assertEqual(self.names([("characters", v)], self.p), [("characters", v)])
        set_lora_binding(self.d, "characters", "Alice", self.p, NEW, 1.0)
        self.assertEqual(self.names([("characters", v)], self.p), [])

    def test_deduplicated_and_ordered(self):
        self.entry("characters", "A", lora=OLD)
        self.entry("tools", "T", lora=OLD)
        got = self.names([("tools", "T"), ("characters", "A"), ("tools", "T")], self.p)
        self.assertEqual(got, [("tools", "T"), ("characters", "A")])

    def test_unknown_binding_id_is_still_a_binding_elsewhere(self):
        # An id nobody defines is not a profile: it cannot make an entry
        # "bound elsewhere" through load_lora_profiles, but resolution of
        # the requested profile itself never reads it either.
        self.entry("tools", "Fixer", loras={"ghost": {"lora": NEW, "strength": 1.0}})
        self.assertEqual(self.names([("tools", "Fixer")], self.p), [])


class TestDependencyCheck(Case):
    def setUp(self):
        super().setUp()
        self.p = self.profile("Anima")

    def test_scan_includes_extra_bindings(self):
        self.entry("characters", "Alice", lora="Here\\ok.safetensors",
                   loras={self.p: {"lora": "Gone\\x.safetensors", "strength": 1.0}})
        count, missing = scan_library_lora_dependencies(
            self.d, CATEGORIES, ["Here\\ok.safetensors"])
        self.assertEqual(missing, {"Gone\\x.safetensors": [("characters", "Alice")]})
        self.assertEqual(count, 1)

    def test_scan_reports_one_entry_once_per_path(self):
        self.entry("characters", "Alice", lora="Gone\\x.safetensors",
                   loras={self.p: {"lora": "Gone\\x.safetensors", "strength": 1.0}})
        _count, missing = scan_library_lora_dependencies(self.d, CATEGORIES, [])
        self.assertEqual(missing, {"Gone\\x.safetensors": [("characters", "Alice")]})

    def test_scan_ignores_unknown_profile_ids(self):
        self.entry("characters", "Alice",
                   loras={"ghost": {"lora": "Gone\\x.safetensors", "strength": 1.0}})
        _count, missing = scan_library_lora_dependencies(self.d, CATEGORIES, [])
        self.assertEqual(missing, {})

    def test_scan_legacy_behavior_unchanged(self):
        self.entry("characters", "Alice", lora="Gone\\x.safetensors")
        self.entry("outfits", "Alice_Canon_2", lora="Gone\\y.safetensors")
        _count, missing = scan_library_lora_dependencies(self.d, CATEGORIES, [])
        self.assertEqual(missing["Gone\\x.safetensors"], [("characters", "Alice")])
        self.assertEqual(missing["Gone\\y.safetensors"], [("outfits", "Alice — Canon 2")])

    def test_status_is_worst_of_bindings(self):
        self.entry("characters", "Alice", lora="A\\ok.safetensors",
                   loras={self.p: {"lora": "B\\gone.safetensors", "strength": 1.0}})
        self.entry("characters", "Bob", lora="A\\ok.safetensors")
        status = compute_lora_dependency_status(self.d, CATEGORIES, ["A\\ok.safetensors"])
        self.assertEqual(status[("characters", "Alice")], "missing")
        self.assertEqual(status[("characters", "Bob")], "ok")

    def test_status_conflict_beats_missing(self):
        avail = ["A\\dup.safetensors", "B\\dup.safetensors"]
        self.entry("characters", "Alice", lora="A\\dup.safetensors",
                   loras={self.p: {"lora": "C\\gone.safetensors", "strength": 1.0}})
        status = compute_lora_dependency_status(self.d, CATEGORIES, avail)
        self.assertEqual(status[("characters", "Alice")], "conflict")

    def test_status_entry_with_only_extra_binding(self):
        self.entry("tools", "Fixer",
                   loras={self.p: {"lora": "A\\ok.safetensors", "strength": 1.0}})
        status = compute_lora_dependency_status(self.d, CATEGORIES, ["A\\ok.safetensors"])
        self.assertEqual(status[("tools", "Fixer")], "ok")

    def test_rows_name_the_profile(self):
        self.entry("characters", "Alice", lora="A\\ok.safetensors",
                   loras={self.p: {"lora": "B\\gone.safetensors", "strength": 1.0}})
        self.entry("outfits", "Alice_Canon_1",
                   loras={self.p: {"lora": "A\\ok.safetensors", "strength": 1.0}})
        rows = compute_lora_binding_rows(self.d, CATEGORIES, ["A\\ok.safetensors"])
        got = {(r["category"], r["name"], r["profile_id"], r["status"]) for r in rows}
        self.assertEqual(got, {
            ("characters", "Alice", None, "ok"),
            ("characters", "Alice", self.p, "missing"),
            ("outfits", "Alice — Canon 1", self.p, "ok"),
        })

    def test_apply_candidate_rewrites_every_matching_binding(self):
        self.entry("characters", "Alice", lora=OLD,
                   loras={self.p: {"lora": OLD, "strength": 0.5},
                          "other": {"lora": "Keep\\k.safetensors", "strength": 1.0}})
        n = apply_lora_candidate(self.d, OLD, NEW, [("characters", "Alice")])
        self.assertEqual(n, 1)
        meta = load_library_meta(self.d, "characters", "Alice")
        self.assertEqual(meta["lora"], NEW)
        self.assertEqual(meta["loras"][self.p], {"lora": NEW, "strength": 0.5})
        self.assertEqual(meta["loras"]["other"]["lora"], "Keep\\k.safetensors")

    def test_apply_candidate_extra_binding_only(self):
        self.entry("tools", "Fixer", loras={self.p: {"lora": OLD, "strength": 0.5}})
        self.assertEqual(apply_lora_candidate(self.d, OLD, NEW, [("tools", "Fixer")]), 1)
        self.assertEqual(
            get_lora_binding(load_library_meta(self.d, "tools", "Fixer"), self.p), (NEW, 0.5))

    def test_apply_candidate_canon_outfit_display_name(self):
        self.entry("outfits", "Alice_Canon_3", lora=OLD)
        self.assertEqual(
            apply_lora_candidate(self.d, OLD, NEW, [("outfits", "Alice — Canon 3")]), 1)
        self.assertEqual(load_library_meta(self.d, "outfits", "Alice_Canon_3")["lora"], NEW)

    def test_apply_candidate_skips_entry_changed_since_scan(self):
        self.entry("characters", "Alice", lora="Different\\z.safetensors")
        self.assertEqual(apply_lora_candidate(self.d, OLD, NEW, [("characters", "Alice")]), 0)

    def test_apply_candidate_keeps_video_alias_and_variation_link(self):
        """Regression: it used to drop `video_ext` (and would drop loras)."""
        self.entry("characters", "Alice")
        v = create_character_variation(self.d, "Alice", label="Red")
        save_library_meta(self.d, "characters", v, lora=OLD, lora_strength=0.8,
                          source_url="http://src", video_ext=".mp4",
                          loras={self.p: {"lora": "Z\\z.safetensors", "strength": 1.0}})
        apply_lora_candidate(self.d, OLD, NEW, [("characters", v)])
        meta = load_library_meta(self.d, "characters", v)
        self.assertEqual(meta["lora"], NEW)
        self.assertEqual(meta["lora_strength"], 0.8)
        self.assertEqual(meta["video_ext"], ".mp4")
        self.assertEqual(meta["source_url"], "http://src")
        self.assertEqual(meta["variation_of"], "Alice")
        self.assertEqual(meta["variation_label"], "Red")
        self.assertEqual(meta["loras"][self.p]["lora"], "Z\\z.safetensors")

    def test_apply_candidate_keeps_alias_on_canon_outfit(self):
        self.entry("outfits", "Alice_Canon_1", lora=OLD, display_alias="Suit",
                   video_ext=".webm")
        apply_lora_candidate(self.d, OLD, NEW, [("outfits", "Alice — Canon 1")])
        meta = load_library_meta(self.d, "outfits", "Alice_Canon_1")
        self.assertEqual((meta["display_alias"], meta["video_ext"]), ("Suit", ".webm"))


class TestImportByProfileId(Case):
    def setUp(self):
        super().setUp()
        self.src = tempfile.mkdtemp()
        init_folders(self.src, CATEGORIES)
        self.addCleanup(shutil.rmtree, self.src, ignore_errors=True)
        self.zip_dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.zip_dir, ignore_errors=True)

    def build_source(self, profiles, entry_loras):
        write_entry(self.src, "characters", "Alice")
        save_library_meta(self.src, "characters", "Alice", loras=entry_loras)
        save_lora_profiles(self.src, profiles)

    def do_import(self, report=None):
        zip_path = os.path.join(self.zip_dir, "lib.zip")
        export_library(self.src, zip_path)
        tmp = os.path.join(self.zip_dir, "extracted")
        extract_library_zip(zip_path, tmp)
        folders_file = os.path.join(self.d, "_folders.json")
        return merge_imported_library(self.d, tmp, CATEGORIES, {}, folders_file, report=report)

    def test_unknown_profile_is_added_with_its_id_and_name(self):
        self.build_source([{"id": "zz1111", "name": "Anima"}],
                          {"zz1111": {"lora": NEW, "strength": 0.4}})
        report = {}
        imported, _skipped = self.do_import(report)
        self.assertIn(("characters", "Alice"), imported)
        self.assertEqual(load_lora_profiles(self.d), [{"id": "zz1111", "name": "Anima"}])
        self.assertEqual(
            get_lora_binding(load_library_meta(self.d, "characters", "Alice"), "zz1111"),
            (NEW, 0.4))
        self.assertEqual(report["added_lora_profiles"], [{"id": "zz1111", "name": "Anima"}])

    def test_same_id_is_the_same_profile_local_name_wins(self):
        save_lora_profiles(self.d, [{"id": "zz1111", "name": "My Anima"}])
        self.build_source([{"id": "zz1111", "name": "Anima"}],
                          {"zz1111": {"lora": NEW, "strength": 1.0}})
        self.do_import()
        self.assertEqual(load_lora_profiles(self.d), [{"id": "zz1111", "name": "My Anima"}])

    def test_name_clash_with_different_id_gets_suffix_never_matched_by_name(self):
        save_lora_profiles(self.d, [{"id": "loc111", "name": "Anima"}])
        self.build_source([{"id": "zz1111", "name": "Anima"}],
                          {"zz1111": {"lora": NEW, "strength": 1.0}})
        self.do_import()
        profiles = {p["id"]: p["name"] for p in load_lora_profiles(self.d)}
        self.assertEqual(profiles, {"loc111": "Anima", "zz1111": "Anima (2)"})

    def test_referenced_id_missing_from_zip_becomes_a_placeholder(self):
        # Session 85 (D67): the binding is kept and the model shows up as
        # a placeholder instead of being ignored (which used to hide it).
        self.build_source([], {"ghost": {"lora": NEW, "strength": 1.0}})
        report = {}
        self.do_import(report)
        self.assertEqual(load_lora_profiles(self.d),
                         [{"id": "ghost", "name": "Imported model ghost"}])
        self.assertEqual(report["placeholder_lora_profiles"],
                         [{"id": "ghost", "name": "Imported model ghost"}])
        self.assertEqual(report["kept_lora_bindings"], 1)
        meta = load_library_meta(self.d, "characters", "Alice")
        self.assertEqual(get_lora_binding(meta, "ghost"), (NEW, 1.0))
        self.assertEqual(get_model_preset(self.d, "ghost")["incomplete"], True)

    def test_unreferenced_profiles_are_not_added(self):
        self.build_source([{"id": "zz1111", "name": "Anima"}, {"id": "zz2222", "name": "Spare"}],
                          {"zz1111": {"lora": NEW, "strength": 1.0}})
        self.do_import()
        self.assertEqual([p["id"] for p in load_lora_profiles(self.d)], ["zz1111"])

    def test_limit_does_not_drop_referenced_profiles(self):
        for i in range(MAX_LORA_PROFILES):
            add_lora_profile(self.d, f"Local{i}")
        self.build_source([{"id": "zz1111", "name": "Anima"}],
                          {"zz1111": {"lora": NEW, "strength": 1.0}})
        self.do_import()
        self.assertIn("zz1111", [p["id"] for p in load_lora_profiles(self.d)])

    def test_skipped_existing_entry_adds_no_profile(self):
        write_entry(self.d, "characters", "Alice")
        self.build_source([{"id": "zz1111", "name": "Anima"}],
                          {"zz1111": {"lora": NEW, "strength": 1.0}})
        imported, skipped = self.do_import()
        self.assertEqual(imported, [])
        self.assertIn(("characters", "Alice"), skipped)
        self.assertEqual(load_lora_profiles(self.d), [])

    def test_library_without_profiles_imports_as_before(self):
        write_entry(self.src, "characters", "Alice")
        save_library_meta(self.src, "characters", "Alice", lora=OLD)
        imported, _ = self.do_import()
        self.assertEqual(imported, [("characters", "Alice")])
        self.assertEqual(load_lora_profiles(self.d), [])
        self.assertFalse(os.path.exists(lora_profiles_path(self.d)))


if __name__ == "__main__":
    unittest.main()
