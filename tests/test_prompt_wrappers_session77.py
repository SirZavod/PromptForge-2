"""Session 77 - assembly wrappers and the legacy wrapper migration.

Pure data, no Qt. Two things are under test:

1. `resolve_prompt_wrappers(settings)` (D46/D48): the new row list, the
   migration of `multi_char_wrapper*`, and the tolerant reader that has
   to survive any settings file a user can produce by hand.
2. The four block builders and `generate_standard_prompt` applying
   those rows per scope (D47): nesting order, period outside the
   outermost wrapper, labels outside everything, `apply` on the two
   character scopes, and never wrapping empty text.

The legacy half is checked against a frozen copy of the pre-S77
character builder (`legacy_characters_block` below), so a change to the
new code cannot quietly change what an old settings file prints.

Run:  python -m pytest tests/test_prompt_wrappers_session77.py -q
"""
import json
import os
import shutil
import tempfile
import unittest

from backend.constants import (
    LLM_APPLY_SCOPES,
    LLM_SCOPES,
    PREFIXES,
    PROMPT_WRAPPERS_SETTING,
)
from backend.file_manager import (
    load_json,
    normalize_prompt_wrappers,
    read_file_content,
    save_library_meta,
    save_prompt_wrappers,
)
from backend.prompt_builder import (
    build_characters_block,
    build_scenario_block,
    build_style_block,
    build_tools_block,
    generate_custom_prompt,
    generate_standard_prompt,
    resolve_character_wrapper,
    resolve_prompt_wrappers,
)

BLOCK_ORDER = ["style", "characters", "scenario", "tools"]

NAMES = ["Alice", "Bob", "Cara", "Dan", "Eve", "Fay", "Gus"]


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


def legacy_characters_block(data_dir, valid_chars, prefix, suffix):
    """A frozen copy of the Session 55 builder: the oracle for D48.

    Deliberately written the old way (join first, then strip one
    trailing period, then wrap), so byte-identical output is checked
    against the old algorithm and not against the new one.
    """
    char_lines = []
    count = len(valid_chars)
    wrap = count > 1 and bool(prefix) and bool(suffix)
    for idx, slot in enumerate(valid_chars):
        c_name = slot["char_name"]
        owner = slot.get("outfit_owner") or c_name
        c_tags = read_file_content(data_dir, "characters", c_name)
        selection = slot.get("outfit_selection", "")
        o_tags = ""
        if selection and selection != "None":
            if selection.startswith("Canon "):
                o_tags = read_file_content(
                    data_dir, "outfits", f"{owner}_Canon_{selection.split(' ')[1]}")
            else:
                o_tags = read_file_content(data_dir, "outfits", selection)
        full = f"{c_tags}, {o_tags}" if o_tags else c_tags
        full = full.rstrip()
        if wrap and full:
            if full.endswith("."):
                full = full[:-1].rstrip()
            full = f"{prefix}{full}{suffix}"
        if full and not full.endswith("."):
            full += "."
        if count > 1:
            label = PREFIXES[idx] if idx < len(PREFIXES) else f"Character {idx + 1}:"
            char_lines.append(f"{label} {full}")
        else:
            char_lines.append(full)
    return "\n".join(char_lines)


class WrapperFixture(unittest.TestCase):
    def setUp(self):
        self.data_dir = tempfile.mkdtemp(prefix="pf_s77_")
        self.addCleanup(shutil.rmtree, self.data_dir, True)
        for name in NAMES:
            _write(os.path.join(self.data_dir, "characters", f"{name}.txt"),
                   f"{name.lower()} tags")
        # Deliberately already ends with a period.
        _write(os.path.join(self.data_dir, "characters", "Cara.txt"),
               "cara tags.")
        _write(os.path.join(self.data_dir, "outfits", "Alice_Canon_1.txt"),
               "red dress")
        _write(os.path.join(self.data_dir, "outfits", "Uniform.txt"),
               "school uniform")
        _write(os.path.join(self.data_dir, "styles", "Anime.txt"), "anime style")
        _write(os.path.join(self.data_dir, "scenarios", "Beach.txt"), "on a beach")
        _write(os.path.join(self.data_dir, "tools", "Quality.txt"), "best quality")
        _write(os.path.join(self.data_dir, "tools", "Cinematic.txt"),
               "cinematic lighting")
        save_library_meta(self.data_dir, "tools", "Quality", force_first=True)

    def chars(self, count, outfit=None):
        slots = [{"char_name": NAMES[i], "outfit_selection": outfit or ""}
                 for i in range(count)]
        return slots

    def full_prompt(self, count=2, wrappers=None, legacy=("", ""), blocks=True):
        kwargs = dict(
            data_dir=self.data_dir,
            style_name="Anime" if blocks else "None",
            valid_chars=self.chars(count),
            scenario_name="Beach" if blocks else "None",
            active_tool_names=["Cinematic"] if blocks else [],
            block_order=BLOCK_ORDER,
        )
        if wrappers is not None:
            kwargs["wrappers"] = wrappers
        else:
            kwargs["character_wrapper_prefix"] = legacy[0]
            kwargs["character_wrapper_suffix"] = legacy[1]
        return generate_standard_prompt(**kwargs)


# ------------------------------------------------------------------
# Tolerant reader and migration (D46/D48)
# ------------------------------------------------------------------
class ResolveTests(WrapperFixture):
    def test_nothing_saved_means_no_wrappers(self):
        self.assertEqual(resolve_prompt_wrappers(None), [])
        self.assertEqual(resolve_prompt_wrappers({}), [])

    def test_non_dict_settings_are_accepted(self):
        self.assertEqual(resolve_prompt_wrappers(["nope"]), [])

    def test_legacy_presets_become_one_character_outfit_row(self):
        for mode, pair in (("round", ("(", ")")), ("square", ("[", "]")),
                           ("pipe", ("|", "|"))):
            rows = resolve_prompt_wrappers({"multi_char_wrapper": mode})
            self.assertEqual(len(rows), 1, mode)
            self.assertEqual(rows[0]["scope"], "character_outfit")
            self.assertEqual((rows[0]["prefix"], rows[0]["suffix"]), pair)
            self.assertEqual(rows[0]["apply"], "multiple")

    def test_legacy_none_and_unknown_are_off(self):
        self.assertEqual(resolve_prompt_wrappers({"multi_char_wrapper": "none"}), [])
        self.assertEqual(resolve_prompt_wrappers({"multi_char_wrapper": "banana"}), [])

    def test_legacy_custom_needs_both_halves(self):
        both = {"multi_char_wrapper": "custom",
                "multi_char_wrapper_prefix": "<", "multi_char_wrapper_suffix": ">"}
        self.assertEqual(resolve_prompt_wrappers(both)[0]["prefix"], "<")
        self.assertEqual(resolve_prompt_wrappers(both)[0]["apply"], "multiple")
        for half in ({"multi_char_wrapper": "custom",
                      "multi_char_wrapper_prefix": "<"},
                     {"multi_char_wrapper": "custom",
                      "multi_char_wrapper_suffix": ">"}):
            self.assertEqual(resolve_prompt_wrappers(half), [])

    def test_saved_list_wins_over_a_legacy_setting(self):
        settings = {"multi_char_wrapper": "round",
                    PROMPT_WRAPPERS_SETTING: [
                        {"scope": "character_outfit", "prefix": "<", "suffix": ">"}]}
        self.assertEqual(resolve_prompt_wrappers(settings)[0]["prefix"], "<")

    def test_an_emptied_list_does_not_resurrect_the_legacy_pair(self):
        settings = {"multi_char_wrapper": "round", PROMPT_WRAPPERS_SETTING: []}
        self.assertEqual(resolve_prompt_wrappers(settings), [])

    def test_a_broken_list_does_not_resurrect_the_legacy_pair(self):
        settings = {"multi_char_wrapper": "round", PROMPT_WRAPPERS_SETTING: "junk"}
        self.assertEqual(resolve_prompt_wrappers(settings), [])

    def test_legacy_reader_still_answers_the_old_way(self):
        self.assertEqual(resolve_character_wrapper({"multi_char_wrapper": "round"}),
                         ("(", ")"))


class NormalizeTests(unittest.TestCase):
    def test_garbage_is_dropped(self):
        self.assertEqual(normalize_prompt_wrappers(None), [])
        self.assertEqual(normalize_prompt_wrappers("x"), [])
        self.assertEqual(normalize_prompt_wrappers([None, 5, "x", []]), [])

    def test_unknown_and_duplicate_scopes(self):
        rows = normalize_prompt_wrappers([
            {"scope": "banana", "prefix": "<", "suffix": ">"},
            {"scope": "style", "prefix": "<s>", "suffix": "</s>"},
            {"scope": "style", "prefix": "<other>", "suffix": "</other>"},
        ])
        self.assertEqual(rows, [{"scope": "style",
                                 "prefix": "<s>", "suffix": "</s>"}])

    def test_blank_rows_do_not_block_a_later_row_of_the_same_scope(self):
        rows = normalize_prompt_wrappers([
            {"scope": "tools", "prefix": "", "suffix": ""},
            {"scope": "tools", "prefix": "[", "suffix": "]"},
        ])
        self.assertEqual(rows, [{"scope": "tools", "prefix": "[", "suffix": "]"}])

    def test_one_half_is_kept_and_the_other_becomes_empty(self):
        rows = normalize_prompt_wrappers([
            {"scope": "scenario", "prefix": "<", "suffix": None}])
        self.assertEqual(rows, [{"scope": "scenario", "prefix": "<", "suffix": ""}])

    def test_apply_only_survives_on_the_character_scopes(self):
        rows = normalize_prompt_wrappers([
            {"scope": "style", "prefix": "<", "suffix": ">", "apply": "always"},
            {"scope": "character", "prefix": "<", "suffix": ">", "apply": "always"},
        ])
        self.assertNotIn("apply", rows[0])
        self.assertEqual(rows[1]["apply"], "always")

    def test_unknown_apply_falls_back_to_multiple(self):
        rows = normalize_prompt_wrappers([
            {"scope": "character_outfit", "prefix": "<", "suffix": ">",
             "apply": "sometimes"}])
        self.assertEqual(rows[0]["apply"], "multiple")

    def test_scopes_are_normalised_to_lower_case(self):
        rows = normalize_prompt_wrappers([{"scope": " Style ",
                                           "prefix": "<", "suffix": ">"}])
        self.assertEqual(rows[0]["scope"], "style")

    def test_constants_agree(self):
        self.assertEqual(PROMPT_WRAPPERS_SETTING, "prompt_wrappers")
        self.assertEqual(LLM_APPLY_SCOPES, ("character", "character_outfit"))
        self.assertEqual(len(LLM_SCOPES), 6)


# ------------------------------------------------------------------
# D48: a legacy settings file prints byte-identically
# ------------------------------------------------------------------
class LegacyMigrationTests(WrapperFixture):
    CASES = [
        {},
        {"multi_char_wrapper": "none"},
        {"multi_char_wrapper": "round"},
        {"multi_char_wrapper": "square"},
        {"multi_char_wrapper": "pipe"},
        {"multi_char_wrapper": "custom",
         "multi_char_wrapper_prefix": "<", "multi_char_wrapper_suffix": ">"},
        {"multi_char_wrapper": "custom", "multi_char_wrapper_prefix": "<"},
    ]

    def test_full_prompts_are_byte_identical_for_every_old_setting(self):
        for settings in self.CASES:
            prefix, suffix = resolve_character_wrapper(settings)
            rows = resolve_prompt_wrappers(settings)
            for count in (0, 1, 2, 6, 7):
                old = self.full_prompt(count, legacy=(prefix, suffix))
                new = self.full_prompt(count, wrappers=rows)
                self.assertEqual(
                    old, new, f"{settings} with {count} characters")

    def test_character_blocks_match_the_frozen_old_builder(self):
        for settings in self.CASES:
            prefix, suffix = resolve_character_wrapper(settings)
            rows = resolve_prompt_wrappers(settings)
            for count in (0, 1, 2, 6, 7):
                old = legacy_characters_block(
                    self.data_dir, self.chars(count), prefix, suffix)
                new = build_characters_block(
                    self.data_dir, self.chars(count), wrappers=rows)
                self.assertEqual(old, new, f"{settings} with {count} characters")

    def test_migrated_round_looks_exactly_like_before(self):
        rows = resolve_prompt_wrappers({"multi_char_wrapper": "round"})
        self.assertEqual(
            build_characters_block(self.data_dir, self.chars(2), wrappers=rows),
            "First: (alice tags).\nSecond: (bob tags).")

    def test_migrated_round_covers_the_outfit_inside_the_pair(self):
        rows = resolve_prompt_wrappers({"multi_char_wrapper": "round"})
        chars = self.chars(2)
        chars[0]["outfit_selection"] = "Canon 1"
        self.assertEqual(
            build_characters_block(self.data_dir, chars, wrappers=rows),
            "First: (alice tags, red dress).\nSecond: (bob tags).")

    def test_seventh_character_uses_the_generated_label(self):
        rows = resolve_prompt_wrappers({"multi_char_wrapper": "round"})
        text = build_characters_block(self.data_dir, self.chars(7), wrappers=rows)
        self.assertEqual(text.split("\n")[6], "Seventh: (gus tags).")
        self.assertTrue(text.startswith("First: (alice tags)."))

    def test_no_characters_is_empty_for_every_preset(self):
        for settings in self.CASES:
            self.assertEqual(
                build_characters_block(self.data_dir, [],
                                       wrappers=resolve_prompt_wrappers(settings)),
                "", settings)

    def test_single_character_is_never_wrapped_by_a_migrated_row(self):
        rows = resolve_prompt_wrappers({"multi_char_wrapper": "square"})
        self.assertEqual(
            build_characters_block(self.data_dir, self.chars(1), wrappers=rows),
            "alice tags.")


# ------------------------------------------------------------------
# D47: scopes, nesting, period, labels
# ------------------------------------------------------------------
def rows(*items):
    """`rows(("style", "<s>", "</s>"))` -> normalised row dicts."""
    return [{"scope": scope, "prefix": prefix, "suffix": suffix}
            for scope, prefix, suffix in items]


class StyleScopeTests(WrapperFixture):
    def test_style_block_is_wrapped_as_built(self):
        self.assertEqual(
            build_style_block(self.data_dir, "Anime", 2, wrappers=rows(
                ("style", "<s>", "</s>"))),
            "<s>anime style, a scene of 2 characters</s>")

    def test_single_character_style_keeps_its_short_form(self):
        # The count phrase is cut by the pre-existing S55-era rule, which
        # leaves the comma that was glued to the style tags; byte-for-byte
        # the same as before, wrapper included.
        self.assertEqual(
            build_style_block(self.data_dir, "Anime", 1, wrappers=rows(
                ("style", "<s>", "</s>"))),
            "<s>anime style,</s>")

    def test_no_style_is_not_wrapped(self):
        self.assertEqual(
            build_style_block(self.data_dir, "None", 0, wrappers=rows(
                ("style", "<s>", "</s>"))),
            "")

    def test_count_phrase_alone_is_wrapped(self):
        self.assertEqual(
            build_style_block(self.data_dir, "None", 2, wrappers=rows(
                ("style", "<s>", "</s>"))),
            "<s>a scene of 2 characters</s>")


class ScenarioAndToolsTests(WrapperFixture):
    def test_scenario_is_wrapped(self):
        self.assertEqual(
            build_scenario_block(self.data_dir, "Beach",
                                 wrappers=rows(("scenario", "<sc>", "</sc>"))),
            "<sc>on a beach</sc>")

    def test_missing_scenario_is_not_wrapped(self):
        self.assertEqual(
            build_scenario_block(self.data_dir, "None",
                                 wrappers=rows(("scenario", "<sc>", "</sc>"))),
            "")

    def test_both_tool_strings_are_wrapped_separately(self):
        force, regular = build_tools_block(
            self.data_dir, ["Quality", "Cinematic"],
            wrappers=rows(("tools", "<t>", "</t>")))
        self.assertEqual(force, "<t>best quality</t>")
        self.assertEqual(regular, "<t>cinematic lighting</t>")

    def test_force_first_tools_stay_first_and_stay_wrapped(self):
        text = generate_standard_prompt(
            self.data_dir, "None", self.chars(2), "None",
            ["Quality", "Cinematic"], ["characters", "tools"],
            wrappers=rows(("tools", "<t>", "</t>")))
        self.assertEqual(
            text,
            "<t>best quality</t>\n\nFirst: alice tags.\nSecond: bob tags."
            "\n\n<t>cinematic lighting</t>")

    def test_empty_tools_are_not_wrapped(self):
        force, regular = build_tools_block(
            self.data_dir, [], wrappers=rows(("tools", "<t>", "</t>")))
        self.assertEqual((force, regular), ("", ""))


class CharacterScopeTests(WrapperFixture):
    NESTED = rows(("character", "<c>", "</c>"),
                  ("outfit", "<o>", "</o>"),
                  ("character_outfit", "<co>", "</co>"))

    def test_nesting_order_and_period_outside(self):
        chars = self.chars(2)
        chars[0]["outfit_selection"] = "Canon 1"
        self.assertEqual(
            build_characters_block(self.data_dir, chars, wrappers=self.NESTED),
            "First: <co><c>alice tags</c>, <o>red dress</o></co>."
            "\nSecond: <co><c>bob tags</c></co>.")

    def test_character_row_wraps_only_the_character_tags(self):
        chars = self.chars(2)
        chars[0]["outfit_selection"] = "Canon 1"
        self.assertEqual(
            build_characters_block(
                self.data_dir, chars, wrappers=rows(("character", "<c>", "</c>"))),
            "First: <c>alice tags</c>, red dress.\nSecond: <c>bob tags</c>.")

    def test_outfit_row_wraps_only_the_outfit(self):
        chars = self.chars(2)
        chars[0]["outfit_selection"] = "Uniform"
        self.assertEqual(
            build_characters_block(
                self.data_dir, chars, wrappers=rows(("outfit", "<o>", "</o>"))),
            "First: alice tags, <o>school uniform</o>.\nSecond: bob tags.")

    def test_outfit_row_leaves_characters_without_an_outfit_alone(self):
        text = build_characters_block(
            self.data_dir, self.chars(2), wrappers=rows(("outfit", "<o>", "</o>")))
        self.assertNotIn("<o>", text)

    def test_period_moves_outside_the_outermost_pair(self):
        text = build_characters_block(
            self.data_dir, self.chars(2, outfit="Uniform"),
            wrappers=rows(("character_outfit", "(", ")")))
        self.assertNotIn(".)", text)
        self.assertTrue(text.endswith(")."))

    def test_labels_stay_outside_the_wrapper(self):
        text = build_characters_block(
            self.data_dir, self.chars(2),
            wrappers=rows(("character_outfit", "[", "]")))
        self.assertTrue(text.startswith("First: [alice tags]."))
        self.assertIn("\nSecond: [bob tags].", text)

    def test_missing_character_is_never_wrapped(self):
        chars = [{"char_name": "Ghost", "outfit_selection": ""},
                 {"char_name": "Bob", "outfit_selection": ""}]
        text = build_characters_block(self.data_dir, chars, wrappers=self.NESTED)
        self.assertNotIn("<co><c></c>", text)
        self.assertEqual(text.split("\n")[0], "First: ")

    def test_empty_slots_emit_no_empty_pair(self):
        text = build_characters_block(self.data_dir, [], wrappers=self.NESTED)
        self.assertEqual(text, "")


class ApplyTests(WrapperFixture):
    def test_multiple_skips_a_single_character(self):
        text = build_characters_block(
            self.data_dir, self.chars(1),
            wrappers=[{"scope": "character_outfit", "prefix": "<", "suffix": ">",
                       "apply": "multiple"}])
        self.assertEqual(text, "alice tags.")

    def test_always_wraps_a_single_character(self):
        text = build_characters_block(
            self.data_dir, self.chars(1),
            wrappers=[{"scope": "character_outfit", "prefix": "<", "suffix": ">",
                       "apply": "always"}])
        self.assertEqual(text, "<alice tags>.")

    def test_character_scope_honours_always_and_multiple(self):
        always = build_characters_block(
            self.data_dir, self.chars(1),
            wrappers=[{"scope": "character", "prefix": "<c>", "suffix": "</c>",
                       "apply": "always"}])
        multiple = build_characters_block(
            self.data_dir, self.chars(1),
            wrappers=[{"scope": "character", "prefix": "<c>", "suffix": "</c>",
                       "apply": "multiple"}])
        self.assertEqual(always, "<c>alice tags</c>.")
        self.assertEqual(multiple, "alice tags.")

    def test_outfit_scope_has_no_apply_rule(self):
        text = build_characters_block(
            self.data_dir, self.chars(1, outfit="Uniform"),
            wrappers=[{"scope": "outfit", "prefix": "<o>", "suffix": "</o>",
                       "apply": "multiple"}])
        self.assertEqual(text, "alice tags, <o>school uniform</o>.")

    def test_always_and_multiple_agree_from_two_characters_on(self):
        def build(apply):
            return build_characters_block(
                self.data_dir, self.chars(2),
                wrappers=[{"scope": "character_outfit", "prefix": "<",
                           "suffix": ">", "apply": apply}])

        self.assertEqual(build("always"), build("multiple"))
        self.assertEqual(build("always"),
                         "First: <alice tags>.\nSecond: <bob tags>.")


class FullPromptTests(WrapperFixture):
    ROWS = rows(("style", "<s>", "</s>"),
                ("character", "<c>", "</c>"),
                ("outfit", "<o>", "</o>"),
                ("character_outfit", "<co>", "</co>"),
                ("scenario", "<sc>", "</sc>"),
                ("tools", "<t>", "</t>"))

    def test_every_scope_reaches_the_prompt(self):
        self.assertEqual(
            self.full_prompt(2, wrappers=self.ROWS),
            "<s>anime style, a scene of 2 characters</s>"
            "\n\nFirst: <co><c>alice tags</c></co>.\nSecond: <co><c>bob tags</c></co>."
            "\n\n<sc>on a beach</sc>"
            "\n\n<t>cinematic lighting</t>")

    def test_a_scope_without_text_leaves_no_trace(self):
        # One character and no style/scenario/tools: the style block is
        # empty, so the style row must not print a bare "<s></s>".
        text = self.full_prompt(1, wrappers=self.ROWS, blocks=False)
        self.assertNotIn("<s>", text)
        self.assertNotIn("<sc>", text)
        self.assertNotIn("<t>", text)
        self.assertEqual(text, "alice tags.")

    def test_no_rows_is_the_old_output(self):
        self.assertEqual(self.full_prompt(2, wrappers=[]),
                         self.full_prompt(2, legacy=("", "")))

    def test_half_a_pair_is_applied_as_that_half(self):
        text = build_scenario_block(
            self.data_dir, "Beach",
            wrappers=rows(("scenario", "<sc>", "")))
        self.assertEqual(text, "<sc>on a beach")

    def test_custom_template_path_stays_untouched(self):
        text = "[Name 1]: [Description 1]."
        out = generate_custom_prompt(text, {1: "Alice"}, {1: "alice tags"},
                                     {1: "red dress"}, "", "", "")
        self.assertEqual(out, "Alice: alice tags.")
        self.assertNotIn("<", out)


# ------------------------------------------------------------------
# settings file writer (S77 item 3)
# ------------------------------------------------------------------
class SettingsFileTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="pf_s77_settings_")
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.path = os.path.join(self.dir, "_settings.json")

    def test_writer_creates_the_key_and_keeps_the_rest(self):
        with open(self.path, "w", encoding="utf-8") as f:
            json.dump({"theme": "dark", "custom_theme_mode": "light"}, f)
        written = save_prompt_wrappers(self.path, [
            {"scope": "style", "prefix": "<", "suffix": ">"}])
        data = load_json(self.path, {})
        self.assertEqual(data["theme"], "dark")
        self.assertEqual(data["custom_theme_mode"], "light")
        self.assertEqual(data[PROMPT_WRAPPERS_SETTING], written)
        self.assertEqual(len(written), 1)

    def test_writer_normalises_before_saving(self):
        save_prompt_wrappers(self.path, [
            {"scope": "banana", "prefix": "<", "suffix": ">"},
            {"scope": "tool", "prefix": "<", "suffix": ">"},
            {"scope": "tools", "prefix": "<", "suffix": ">", "apply": "always"},
            "junk",
        ])
        data = load_json(self.path, {})
        self.assertEqual(
            data[PROMPT_WRAPPERS_SETTING],
            [{"scope": "tools", "prefix": "<", "suffix": ">"}])

    def test_writer_creates_a_missing_file(self):
        save_prompt_wrappers(self.path, [])
        self.assertTrue(os.path.exists(self.path))
        self.assertEqual(load_json(self.path, {})[PROMPT_WRAPPERS_SETTING], [])

    def test_writer_survives_a_corrupt_file(self):
        with open(self.path, "w", encoding="utf-8") as f:
            f.write("{not json")
        save_prompt_wrappers(self.path, [
            {"scope": "scenario", "prefix": "[", "suffix": "]"}])
        data = load_json(self.path, {})
        self.assertEqual(len(data[PROMPT_WRAPPERS_SETTING]), 1)

    def test_saved_rows_survive_a_round_trip_through_the_resolver(self):
        save_prompt_wrappers(self.path, [
            {"scope": "character_outfit", "prefix": "(", "suffix": ")",
             "apply": "always"}])
        settings = load_json(self.path, {})
        self.assertEqual(resolve_prompt_wrappers(settings),
                         [{"scope": "character_outfit", "prefix": "(",
                           "suffix": ")", "apply": "always"}])


if __name__ == "__main__":
    unittest.main()
