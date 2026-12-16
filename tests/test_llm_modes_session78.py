"""Session 78 — modes: built-ins, the user-mode folder, CRUD, sharing.

Pure data, no Qt. The contract:

- the three built-in modes are D41's records, their prompts are
  Appendix A verbatim (pinned by hash so an accidental edit is caught)
  and callers can never mutate what the next call sees;
- user modes live one file per mode in `llm_modes/`, the loader survives
  anything a hand-edited file can contain, and a built-in id is reserved;
- names are unique case-insensitively, may not equal a built-in name and
  are capped by the sanity limit; ids are generated, never taken from a
  file that an import did not create;
- Duplicate / Rename / Delete / Export / Import / load-from-.txt follow
  D42: new ids on import, never auto-activated, the limit enforced.

Run:  python -m pytest tests/test_llm_modes_session78.py -q
"""
import hashlib
import json
import os
import shutil
import tempfile
import unittest

from backend.constants import (
    LLM_BUILTIN_MODE_IDS,
    LLM_BUILTIN_MODE_MAX_TOKENS,
    LLM_BUILTIN_MODE_NAMES,
    LLM_CLEANING_DEFAULTS,
    LLM_MODE_LIMIT,
    LLM_MODE_NAME_MAX_LENGTH,
    LLM_MODES_DIR_NAME,
)
from backend.llm_builtin_modes import (
    builtin_mode_ids,
    builtin_modes,
    get_builtin_mode,
    is_builtin_mode,
)
from backend.llm_modes import (
    MODE_ERROR_TEXT,
    ModeError,
    create_user_mode,
    delete_user_mode,
    duplicate_mode,
    export_mode,
    find_mode,
    import_mode,
    load_all_modes,
    load_user_modes,
    modes_dir,
    name_problem,
    new_user_mode,
    normalize_cleaning,
    normalize_mode,
    normalize_sampling,
    read_system_prompt_file,
    rename_user_mode,
    resolve_active_mode,
    save_user_mode,
    validate_mode_name,
)

# SHA-256 of the Appendix A blocks, computed when the module was written
# from the plan. A deliberate prompt change needs a new value here.
PROMPT_HASHES = {
    "builtin_tags_strict": "007328769e07b8b3",
    "builtin_tags_nonstrict": "077935d9f02b1ccb",
    "builtin_prose": "168d1560be9316dd",
}


def _hash16(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def _write_json(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)


def _mode(name, ident, **extra):
    record = {
        "id": ident,
        "name": name,
        "system_prompt": f"prompt for {name}",
        "max_tokens": 300,
        "sampling": {},
        "cleaning": {},
        "markers": [],
    }
    record.update(extra)
    return record


class BuiltinTests(unittest.TestCase):
    def test_three_modes_in_the_planned_order(self):
        modes = builtin_modes()
        self.assertEqual([mode["id"] for mode in modes],
                         list(LLM_BUILTIN_MODE_IDS))
        self.assertEqual([mode["name"] for mode in modes],
                         [LLM_BUILTIN_MODE_NAMES[mode_id]
                          for mode_id in LLM_BUILTIN_MODE_IDS])
        self.assertEqual(builtin_mode_ids(), LLM_BUILTIN_MODE_IDS)

    def test_max_tokens_from_appendix_b(self):
        for mode in builtin_modes():
            self.assertEqual(mode["max_tokens"],
                             LLM_BUILTIN_MODE_MAX_TOKENS[mode["id"]])
        self.assertEqual(
            [mode["max_tokens"] for mode in builtin_modes()], [500, 400, 700])

    def test_records_are_read_only_in_shape(self):
        for mode in builtin_modes():
            self.assertTrue(mode["builtin"])
            self.assertEqual(mode["markers"], [])
            self.assertEqual(mode["sampling"], {})
            self.assertTrue(all(mode["cleaning"].values()))
        self.assertTrue(get_builtin_mode("builtin_prose")["cleaning"]
                        ["clean_underscores"])

    def test_prompts_are_appendix_a_verbatim(self):
        for mode in builtin_modes():
            self.assertEqual(_hash16(mode["system_prompt"]),
                             PROMPT_HASHES[mode["id"]], mode["id"])
            self.assertEqual(mode["system_prompt"],
                             mode["system_prompt"].strip())

    def test_prompt_edges(self):
        strict = get_builtin_mode("builtin_tags_strict")["system_prompt"]
        self.assertTrue(strict.startswith(
            "You are a prompt enhancer for anime image generation models."))
        self.assertTrue(strict.endswith(
            "No explanations, no greetings, no markdown, no quotes."))
        nonstrict = get_builtin_mode("builtin_tags_nonstrict")["system_prompt"]
        self.assertIn("EXAMPLE 3", nonstrict)
        self.assertFalse(nonstrict.endswith("\n"))
        prose = get_builtin_mode("builtin_prose")["system_prompt"]
        self.assertIn("PROSE RULES", prose)
        self.assertIn("150 to 250 words", prose)

    def test_callers_get_fresh_copies(self):
        first = builtin_modes()
        first[0]["name"] = "changed"
        first[0]["markers"].append({"scope": "style", "prefix": "<", "suffix": ">"})
        second = builtin_modes()
        self.assertEqual(second[0]["name"], "Danbooru Tags Strict")
        self.assertEqual(second[0]["markers"], [])

    def test_lookup_helpers(self):
        self.assertTrue(is_builtin_mode("builtin_prose"))
        self.assertFalse(is_builtin_mode("mode_abc"))
        self.assertIsNone(get_builtin_mode("mode_abc"))
        copy = get_builtin_mode("builtin_prose")
        copy["name"] = "local"
        self.assertEqual(get_builtin_mode("builtin_prose")["name"], "Prose")


class Fixture(unittest.TestCase):
    def setUp(self):
        self.data_dir = tempfile.mkdtemp(prefix="pf_s78_modes_")
        self.addCleanup(shutil.rmtree, self.data_dir, True)


class LoaderTests(Fixture):
    def path(self, filename):
        return os.path.join(modes_dir(self.data_dir), filename)

    def test_missing_folder_is_empty_and_not_created(self):
        self.assertEqual(load_user_modes(self.data_dir), [])
        self.assertFalse(os.path.exists(modes_dir(self.data_dir)))

    def test_saved_mode_round_trips(self):
        created = create_user_mode(self.data_dir, "My scene")
        loaded = load_user_modes(self.data_dir)
        self.assertEqual(len(loaded), 1)
        self.assertEqual(loaded[0], created)
        self.assertTrue(os.path.isfile(self.path(created["id"] + ".json")))

    def test_garbage_files_are_skipped(self):
        os.makedirs(modes_dir(self.data_dir))
        with open(self.path("broken.json"), "w", encoding="utf-8") as f:
            f.write("{not json")
        _write_json(self.path("list.json"), [1, 2, 3])
        _write_json(self.path("text.txt"), {"id": "x"})
        problems = []
        self.assertEqual(load_user_modes(self.data_dir, problems=problems), [])
        self.assertEqual({name for name, _reason in problems},
                         {"broken.json", "list.json"})

    def test_reserved_builtin_id_is_ignored(self):
        _write_json(self.path("builtin_prose.json"), _mode("Fake", "builtin_prose"))
        problems = []
        self.assertEqual(load_user_modes(self.data_dir, problems=problems), [])
        self.assertEqual(len(problems), 1)

    def test_file_without_id_uses_its_stem(self):
        _write_json(self.path("mode_from_stem.json"), {
            "name": "From stem", "system_prompt": "x",
        })
        loaded = load_user_modes(self.data_dir)
        self.assertEqual(loaded[0]["id"], "mode_from_stem")
        self.assertEqual(loaded[0]["name"], "From stem")

    def test_unsafe_stem_without_id_is_skipped(self):
        _write_json(self.path("bad name!.json"), {"name": "Nope"})
        self.assertEqual(load_user_modes(self.data_dir), [])

    def test_duplicate_names_are_numbered(self):
        _write_json(self.path("a.json"), _mode("Same", "a"))
        _write_json(self.path("b.json"), _mode("same", "b"))
        _write_json(self.path("c.json"), _mode("SAME", "c"))
        names = [mode["name"] for mode in load_user_modes(self.data_dir)]
        self.assertEqual(names, ["Same", "same (2)", "SAME (3)"])

    def test_a_name_equal_to_a_builtin_is_numbered(self):
        _write_json(self.path("a.json"), _mode("Prose", "a"))
        self.assertEqual(load_user_modes(self.data_dir)[0]["name"], "Prose (2)")

    def test_sorted_by_name_ignoring_case(self):
        for index, name in enumerate(("beta", "Alpha", "gamma")):
            _write_json(self.path(f"m{index}.json"), _mode(name, f"m{index}"))
        self.assertEqual([mode["name"] for mode in load_user_modes(self.data_dir)],
                         ["Alpha", "beta", "gamma"])

    def test_wrong_types_are_tolerated(self):
        _write_json(self.path("weird.json"), {
            "id": "weird",
            "name": 42,
            "system_prompt": None,
            "max_tokens": "lots",
            "sampling": {"temperature": "0.5", "top_k": "40", "nope": 1},
            "cleaning": {"clean_underscores": "true", "strip_think": "false",
                         "unknown": True},
            "markers": "not a list",
        })
        mode = load_user_modes(self.data_dir)[0]
        self.assertEqual(mode["name"], "weird")
        self.assertEqual(mode["system_prompt"], "")
        self.assertEqual(mode["max_tokens"], 500)
        self.assertEqual(mode["sampling"], {"temperature": 0.5, "top_k": 40})
        self.assertFalse(mode["cleaning"]["strip_think"])
        self.assertTrue(mode["cleaning"]["clean_underscores"])
        self.assertEqual(mode["markers"], [])
        self.assertFalse(mode["builtin"])

    def test_bad_limits_fall_back(self):
        for index, value in enumerate((0, -5, 99999, "12", 70.0)):
            _write_json(self.path(f"m{index}.json"),
                        _mode(f"M{index}", f"m{index}", max_tokens=value))
        modes = {mode["id"]: mode["max_tokens"]
                 for mode in load_user_modes(self.data_dir)}
        self.assertEqual(modes, {"m0": 500, "m1": 500, "m2": 500,
                                 "m3": 12, "m4": 70})

    def test_file_names_are_used_in_order_and_limited(self):
        os.makedirs(modes_dir(self.data_dir))
        for index in range(LLM_MODE_LIMIT + 3):
            _write_json(self.path(f"m{index:03d}.json"),
                        _mode(f"Mode {index:03d}", f"m{index:03d}"))
        problems = []
        loaded = load_user_modes(self.data_dir, problems=problems)
        self.assertEqual(len(loaded), LLM_MODE_LIMIT)
        self.assertTrue(any(reason == MODE_ERROR_TEXT["too_many"]
                            for _name, reason in problems))


class NormalizeTests(unittest.TestCase):
    def test_sampling_keeps_numbers_and_zero(self):
        self.assertEqual(
            normalize_sampling({"temperature": "0.7", "min_p": 0,
                                "top_k": "20", "presence_penalty": "",
                                "repeat_penalty": None, "junk": 5}),
            {"temperature": 0.7, "min_p": 0.0, "top_k": 20})

    def test_cleaning_unknown_keys_and_bad_values(self):
        cleaned = normalize_cleaning({"strip_think": "false",
                                      "clean_underscores": "yes",
                                      "strip_fences": "maybe"})
        self.assertFalse(cleaned["strip_think"])
        self.assertTrue(cleaned["clean_underscores"])
        self.assertTrue(cleaned["strip_fences"])  # default kept

    def test_normalize_mode_needs_a_usable_id(self):
        self.assertIsNone(normalize_mode(None))
        self.assertIsNone(normalize_mode("x"))
        self.assertIsNone(normalize_mode({"name": "No id"}))
        self.assertIsNone(normalize_mode({"id": "../escape"}))
        self.assertIsNone(normalize_mode({"id": "builtin_prose"}))

    def test_builtin_flag_is_always_false(self):
        mode = normalize_mode({"id": "a", "name": "A", "builtin": True})
        self.assertFalse(mode["builtin"])

    def test_long_names_are_shortened(self):
        mode = normalize_mode({"id": "a", "name": "x" * 200})
        self.assertEqual(len(mode["name"]), LLM_MODE_NAME_MAX_LENGTH)

    def test_empty_name_falls_back_to_id(self):
        self.assertEqual(normalize_mode({"id": "mode_abc"})["name"], "mode_abc")


class NameTests(Fixture):
    def test_validation(self):
        modes = builtin_modes() + [new_user_mode("Mine", mode_id="mine")]
        self.assertEqual(validate_mode_name("", modes), MODE_ERROR_TEXT["name_empty"])
        self.assertEqual(validate_mode_name("   ", modes),
                         MODE_ERROR_TEXT["name_empty"])
        self.assertEqual(validate_mode_name("x" * 61, modes),
                         MODE_ERROR_TEXT["name_too_long"])
        self.assertEqual(validate_mode_name("mine", modes),
                         MODE_ERROR_TEXT["name_taken"])
        self.assertEqual(validate_mode_name("prose", modes),
                         MODE_ERROR_TEXT["name_taken"])
        self.assertEqual(validate_mode_name("New name", modes), "")
        self.assertEqual(validate_mode_name("Mine", modes, exclude_id="mine"), "")

    def test_codes(self):
        self.assertEqual(name_problem("", []), "name_empty")
        self.assertEqual(name_problem("x" * 61, []), "name_too_long")
        self.assertEqual(name_problem("Prose", []), "name_taken")
        self.assertEqual(name_problem("ok", []), "")


class CrudTests(Fixture):
    def test_create_defaults(self):
        mode = create_user_mode(self.data_dir, "Fresh")
        self.assertRegex(mode["id"], r"^mode_[0-9a-f]{10}$")
        self.assertEqual(mode["name"], "Fresh")
        self.assertEqual(mode["system_prompt"], "")
        self.assertEqual(mode["max_tokens"], 500)
        self.assertEqual(mode["sampling"], {})
        self.assertEqual(mode["markers"], [])
        self.assertFalse(mode["cleaning"]["clean_underscores"])
        self.assertFalse(mode["builtin"])
        self.assertTrue(os.path.isfile(
            os.path.join(modes_dir(self.data_dir), mode["id"] + ".json")))

    def test_create_refuses_duplicates_and_empty_names(self):
        create_user_mode(self.data_dir, "One")
        with self.assertRaises(ModeError) as caught:
            create_user_mode(self.data_dir, "one")
        self.assertEqual(caught.exception.code, "name_taken")
        with self.assertRaises(ModeError) as caught:
            create_user_mode(self.data_dir, "")
        self.assertEqual(caught.exception.code, "name_empty")
        with self.assertRaises(ModeError):
            create_user_mode(self.data_dir, "Prose")

    def test_duplicate_builtin_is_editable_and_new(self):
        copy = duplicate_mode(self.data_dir, "builtin_tags_strict")
        source = get_builtin_mode("builtin_tags_strict")
        self.assertFalse(copy["builtin"])
        self.assertNotEqual(copy["id"], source["id"])
        self.assertEqual(copy["name"], "Danbooru Tags Strict copy")
        self.assertEqual(copy["system_prompt"], source["system_prompt"])
        self.assertEqual(copy["max_tokens"], 500)
        self.assertEqual(load_user_modes(self.data_dir), [copy])

    def test_duplicate_twice_and_unknown(self):
        duplicate_mode(self.data_dir, "builtin_prose")
        second = duplicate_mode(self.data_dir, "builtin_prose")
        self.assertEqual(second["name"], "Prose copy 2")
        with self.assertRaises(ModeError) as caught:
            duplicate_mode(self.data_dir, "mode_missing")
        self.assertEqual(caught.exception.code, "not_found")

    def test_duplicate_copies_content(self):
        first = create_user_mode(self.data_dir, "Source")
        first["system_prompt"] = "hello"
        first["markers"] = [{"scope": "style", "prefix": "[S]", "suffix": "[/S]"}]
        save_user_mode(self.data_dir, first)
        copy = duplicate_mode(self.data_dir, first["id"])
        self.assertEqual(copy["system_prompt"], "hello")
        # Saving normalizes the row shape: `verify` is always a boolean.
        self.assertEqual(copy["markers"],
                         [{"scope": "style", "prefix": "[S]", "suffix": "[/S]",
                           "verify": False}])
        self.assertNotEqual(copy["id"], first["id"])

    def test_builtins_are_unaffected_by_user_changes(self):
        before = builtin_modes()
        copy = duplicate_mode(self.data_dir, "builtin_tags_strict")
        copy["name"] = "Edited copy"
        copy["system_prompt"] = "replaced"
        copy["max_tokens"] = 42
        save_user_mode(self.data_dir, copy)
        create_user_mode(self.data_dir, "Another")
        self.assertEqual(builtin_modes(), before)

    def test_rename(self):
        mode = create_user_mode(self.data_dir, "Old")
        renamed = rename_user_mode(self.data_dir, mode["id"], "New")
        self.assertEqual(renamed["name"], "New")
        self.assertEqual(renamed["id"], mode["id"])
        create_user_mode(self.data_dir, "Other")
        with self.assertRaises(ModeError) as caught:
            rename_user_mode(self.data_dir, mode["id"], "other")
        self.assertEqual(caught.exception.code, "name_taken")
        with self.assertRaises(ModeError) as caught:
            rename_user_mode(self.data_dir, "builtin_prose", "Nope")
        self.assertEqual(caught.exception.code, "builtin")
        with self.assertRaises(ModeError) as caught:
            rename_user_mode(self.data_dir, "mode_missing", "Nope")
        self.assertEqual(caught.exception.code, "not_found")

    def test_delete(self):
        mode = create_user_mode(self.data_dir, "Gone")
        self.assertTrue(delete_user_mode(self.data_dir, mode["id"]))
        self.assertEqual(load_user_modes(self.data_dir), [])
        with self.assertRaises(ModeError) as caught:
            delete_user_mode(self.data_dir, mode["id"])
        self.assertEqual(caught.exception.code, "not_found")
        with self.assertRaises(ModeError) as caught:
            delete_user_mode(self.data_dir, "builtin_prose")
        self.assertEqual(caught.exception.code, "builtin")

    def test_save_refuses_builtin_id_and_duplicate_name(self):
        with self.assertRaises(ModeError) as caught:
            save_user_mode(self.data_dir,
                           _mode("Copy", "builtin_tags_strict"))
        self.assertEqual(caught.exception.code, "bad_file")
        create_user_mode(self.data_dir, "First")
        with self.assertRaises(ModeError) as caught:
            save_user_mode(self.data_dir, _mode("First", "mode_other"))
        self.assertEqual(caught.exception.code, "name_taken")

    def test_save_creates_the_folder(self):
        mode = new_user_mode("New", mode_id="mode_manual")
        saved = save_user_mode(self.data_dir, mode)
        self.assertEqual(saved["id"], "mode_manual")
        self.assertTrue(os.path.isdir(modes_dir(self.data_dir)))

    def test_user_mode_limit(self):
        os.makedirs(modes_dir(self.data_dir))
        for index in range(LLM_MODE_LIMIT):
            _write_json(os.path.join(modes_dir(self.data_dir),
                                     f"m{index:03d}.json"),
                        _mode(f"Mode {index:03d}", f"m{index:03d}"))
        with self.assertRaises(ModeError) as caught:
            create_user_mode(self.data_dir, "Over the limit")
        self.assertEqual(caught.exception.code, "too_many")
        with self.assertRaises(ModeError) as caught:
            duplicate_mode(self.data_dir, "builtin_prose")
        self.assertEqual(caught.exception.code, "too_many")


class ExportImportTests(Fixture):
    def setUp(self):
        super().setUp()
        self.export_path = os.path.join(self.data_dir, "exported.json")

    def test_export_shape(self):
        export_mode(get_builtin_mode("builtin_prose"), self.export_path)
        with open(self.export_path, encoding="utf-8") as f:
            payload = json.load(f)
        self.assertEqual(payload["format"], "promptforge_llm_mode")
        self.assertEqual(payload["version"], 1)
        self.assertIn("system_prompt", payload["mode"])
        self.assertNotIn("id", payload["mode"])
        self.assertNotIn("builtin", payload["mode"])

    def test_round_trip(self):
        exported = get_builtin_mode("builtin_tags_nonstrict")
        export_mode(exported, self.export_path)
        imported = import_mode(self.data_dir, self.export_path)
        self.assertFalse(imported["builtin"])
        self.assertNotEqual(imported["id"], exported["id"])
        self.assertEqual(imported["system_prompt"], exported["system_prompt"])
        self.assertEqual(imported["max_tokens"], 400)
        self.assertEqual(imported["cleaning"], exported["cleaning"])
        self.assertEqual(load_user_modes(self.data_dir), [imported])

    def test_import_never_writes_settings(self):
        export_mode(get_builtin_mode("builtin_prose"), self.export_path)
        import_mode(self.data_dir, self.export_path)
        self.assertFalse(os.path.exists(
            os.path.join(self.data_dir, "_llm_settings.json")))

    def test_imported_names_get_a_suffix(self):
        export_mode(get_builtin_mode("builtin_prose"), self.export_path)
        first = import_mode(self.data_dir, self.export_path)
        second = import_mode(self.data_dir, self.export_path)
        # "Prose" itself belongs to the built-in and is never a user name.
        self.assertEqual(first["name"], "Prose (imported)")
        self.assertEqual(second["name"], "Prose (imported 2)")

    def test_import_accepts_a_plain_mode_dict(self):
        plain = os.path.join(self.data_dir, "plain.json")
        _write_json(plain, {"name": "Plain", "system_prompt": "text",
                            "max_tokens": 123, "sampling": {"temperature": 0.2}})
        imported = import_mode(self.data_dir, plain)
        self.assertEqual(imported["name"], "Plain")
        self.assertEqual(imported["max_tokens"], 123)
        self.assertEqual(imported["sampling"], {"temperature": 0.2})

    def test_import_of_a_file_with_a_builtin_id_still_works(self):
        path = os.path.join(self.data_dir, "copy.json")
        _write_json(path, _mode("Stolen", "builtin_prose"))
        imported = import_mode(self.data_dir, path)
        self.assertEqual(imported["name"], "Stolen")
        self.assertNotIn(imported["id"], LLM_BUILTIN_MODE_IDS)
        self.assertEqual(imported["id"][:5], "mode_")

    def test_import_garbage(self):
        path = os.path.join(self.data_dir, "bad.json")
        with open(path, "w", encoding="utf-8") as f:
            f.write("not json")
        with self.assertRaises(ModeError) as caught:
            import_mode(self.data_dir, path)
        self.assertEqual(caught.exception.code, "bad_file")
        _write_json(path, "just a string")
        with self.assertRaises(ModeError):
            import_mode(self.data_dir, path)

    def test_export_of_a_user_mode_round_trips_markers(self):
        mode = create_user_mode(self.data_dir, "Marked")
        mode["markers"] = [
            {"scope": "style", "prefix": "[S]", "suffix": "[/S]", "verify": True},
            {"scope": "scenario", "prefix": "", "suffix": ""},
        ]
        save_user_mode(self.data_dir, mode)
        export_path = os.path.join(self.data_dir, "marked.json")
        export_mode(mode, export_path)
        imported = import_mode(self.data_dir, export_path)
        self.assertEqual(imported["markers"],
                         [{"scope": "style", "prefix": "[S]", "suffix": "[/S]",
                           "verify": True}])


class PromptFileTests(Fixture):
    def path(self, name="prompt.txt"):
        return os.path.join(self.data_dir, name)

    def test_crlf_and_bom_are_normalised(self):
        with open(self.path(), "wb") as f:
            f.write(b"\xef\xbb\xbfLine one\r\nLine two\r\n")
        self.assertEqual(read_system_prompt_file(self.path()),
                         "Line one\nLine two")

    def test_ends_are_trimmed(self):
        with open(self.path(), "w", encoding="utf-8") as f:
            f.write("\n\n  Hello  \n\n")
        self.assertEqual(read_system_prompt_file(self.path()), "Hello")

    def test_empty_file_is_an_error(self):
        with open(self.path(), "w", encoding="utf-8") as f:
            f.write("   \n\n")
        with self.assertRaises(ModeError) as caught:
            read_system_prompt_file(self.path())
        self.assertEqual(caught.exception.code, "empty_prompt")

    def test_missing_file_is_an_error(self):
        with self.assertRaises(ModeError) as caught:
            read_system_prompt_file(self.path("missing.txt"))
        self.assertEqual(caught.exception.code, "bad_file")


class ActiveModeTests(Fixture):
    def test_builtin_ids_resolve(self):
        for mode_id in LLM_BUILTIN_MODE_IDS:
            self.assertEqual(resolve_active_mode(self.data_dir, mode_id)["id"],
                             mode_id)

    def test_user_mode_resolves(self):
        created = create_user_mode(self.data_dir, "Mine")
        self.assertEqual(resolve_active_mode(self.data_dir, created["id"])["id"],
                         created["id"])

    def test_unknown_and_empty_fall_back_to_the_first_builtin(self):
        self.assertEqual(resolve_active_mode(self.data_dir, "mode_missing")["id"],
                         "builtin_tags_strict")
        self.assertEqual(resolve_active_mode(self.data_dir, "")["id"],
                         "builtin_tags_strict")
        self.assertEqual(resolve_active_mode(self.data_dir, None)["id"],
                         "builtin_tags_strict")

    def test_load_all_starts_with_the_builtins(self):
        create_user_mode(self.data_dir, "Aaa")
        modes = load_all_modes(self.data_dir)
        self.assertEqual([mode["id"] for mode in modes[:3]],
                         list(LLM_BUILTIN_MODE_IDS))
        self.assertEqual(modes[3]["name"], "Aaa")
        self.assertIs(find_mode(modes, modes[3]["id"]), modes[3])
        self.assertIsNone(find_mode(modes, "mode_missing"))

    def test_cleaning_defaults_for_a_new_mode(self):
        mode = new_user_mode("New", mode_id="mode_x")
        self.assertEqual(mode["cleaning"], LLM_CLEANING_DEFAULTS)


if __name__ == "__main__":
    unittest.main()
