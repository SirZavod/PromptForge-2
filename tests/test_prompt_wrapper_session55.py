"""Session 55 — optional multi-character wrapper (Standard template).

Pure data, no Qt. The whole feature is a pair of strings threaded from
Settings into `build_characters_block`, so these tests exercise the
backend directly: the Settings dict -> `resolve_character_wrapper` ->
`generate_standard_prompt` -> the assembled text.

Contract under test:
- off by default and byte-identical to the pre-Session-55 output;
- only the Standard template, only when 2+ characters are selected;
- one pair per character, enclosing tags + outfit, period outside;
- Custom templates are never touched;
- a custom pair with one half empty is treated as off;
- empty/odd input never crashes or emits an empty `()`.

Run:  python -m unittest tests.test_prompt_wrapper_session55 -v
"""
import os
import tempfile
import unittest

from backend.prompt_builder import (
    build_characters_block,
    generate_custom_prompt,
    generate_standard_prompt,
    resolve_character_wrapper,
)

BLOCK_ORDER = ["characters"]

CHARACTERS = {
    "Alice": "alice tags",
    "Bob": "bob tags",
    "Cara": "cara tags.",  # deliberately already ends with a period
}
OUTFITS = {
    "Alice_Canon_1": "red dress",
}


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


def make_data_dir():
    root = tempfile.mkdtemp(prefix="pf_s55_")
    for name, tags in CHARACTERS.items():
        _write(os.path.join(root, "characters", f"{name}.txt"), tags)
    for name, tags in OUTFITS.items():
        _write(os.path.join(root, "outfits", f"{name}.txt"), tags)
    return root


def chars(*names, outfit=None):
    return [{"char_name": name, "outfit_selection": outfit or ""} for name in names]


def build(data_dir, valid_chars, prefix="", suffix=""):
    return build_characters_block(
        data_dir, valid_chars,
        character_wrapper_prefix=prefix, character_wrapper_suffix=suffix)


def standard(data_dir, valid_chars, settings=None):
    prefix, suffix = resolve_character_wrapper(settings or {})
    return generate_standard_prompt(
        data_dir, "None", valid_chars, "None", [], BLOCK_ORDER,
        character_wrapper_prefix=prefix, character_wrapper_suffix=suffix)


class ResolveWrapperTests(unittest.TestCase):
    def test_missing_settings_means_off(self):
        self.assertEqual(resolve_character_wrapper(None), ("", ""))
        self.assertEqual(resolve_character_wrapper({}), ("", ""))

    def test_presets(self):
        self.assertEqual(resolve_character_wrapper({"multi_char_wrapper": "none"}), ("", ""))
        self.assertEqual(resolve_character_wrapper({"multi_char_wrapper": "round"}), ("(", ")"))
        self.assertEqual(resolve_character_wrapper({"multi_char_wrapper": "square"}), ("[", "]"))
        self.assertEqual(resolve_character_wrapper({"multi_char_wrapper": "pipe"}), ("|", "|"))

    def test_unknown_mode_falls_back_to_off(self):
        self.assertEqual(resolve_character_wrapper({"multi_char_wrapper": "banana"}), ("", ""))

    def test_custom_uses_both_stored_strings(self):
        settings = {
            "multi_char_wrapper": "custom",
            "multi_char_wrapper_prefix": "<",
            "multi_char_wrapper_suffix": ">",
        }
        self.assertEqual(resolve_character_wrapper(settings), ("<", ">"))

    def test_custom_with_one_half_is_off(self):
        only_prefix = {
            "multi_char_wrapper": "custom",
            "multi_char_wrapper_prefix": "<",
            "multi_char_wrapper_suffix": "",
        }
        only_suffix = {
            "multi_char_wrapper": "custom",
            "multi_char_wrapper_prefix": "",
            "multi_char_wrapper_suffix": ">",
        }
        self.assertEqual(resolve_character_wrapper(only_prefix), ("<", ""))
        self.assertEqual(resolve_character_wrapper(only_suffix), ("", ">"))
        # And the assembler must not emit a half pair.
        data_dir = make_data_dir()
        self.assertEqual(build(data_dir, chars("Alice", "Bob"), "<", ""),
                         build(data_dir, chars("Alice", "Bob")))
        self.assertEqual(build(data_dir, chars("Alice", "Bob"), "", ">"),
                         build(data_dir, chars("Alice", "Bob")))


class WrapperOffIsUnchangedTests(unittest.TestCase):
    def setUp(self):
        self.data_dir = make_data_dir()

    def test_one_character(self):
        self.assertEqual(build(self.data_dir, chars("Alice")), "alice tags.")

    def test_two_characters(self):
        self.assertEqual(
            build(self.data_dir, chars("Alice", "Bob")),
            "First: alice tags.\nSecond: bob tags.")

    def test_three_characters(self):
        self.assertEqual(
            build(self.data_dir, chars("Alice", "Bob", "Cara")),
            "First: alice tags.\nSecond: bob tags.\nThird: cara tags.")

    def test_default_settings_match_explicit_off(self):
        for names in (("Alice",), ("Alice", "Bob"), ("Alice", "Bob", "Cara")):
            self.assertEqual(
                standard(self.data_dir, chars(*names), {}),
                standard(self.data_dir, chars(*names),
                         {"multi_char_wrapper": "none"}))

    def test_full_prompt_is_byte_identical_with_wrapper_off(self):
        # A wider prompt than just the character block: style + chars +
        # scenario + tools must stay exactly as before.
        _write(os.path.join(self.data_dir, "styles", "Anime.txt"), "anime style")
        _write(os.path.join(self.data_dir, "scenarios", "Beach.txt"), "on a beach")
        _write(os.path.join(self.data_dir, "tools", "Quality.txt"), "best quality")
        kwargs = dict(
            data_dir=self.data_dir, style_name="Anime",
            valid_chars=chars("Alice", "Bob"), scenario_name="Beach",
            active_tool_names=["Quality"],
            block_order=["style", "characters", "scenario", "tools"])
        with_defaults = generate_standard_prompt(**kwargs)
        with_off = generate_standard_prompt(
            **kwargs, character_wrapper_prefix="", character_wrapper_suffix="")
        self.assertEqual(with_defaults, with_off)
        self.assertEqual(
            with_defaults,
            "anime style, a scene of 2 characters"
            "\n\nFirst: alice tags.\nSecond: bob tags."
            "\n\non a beach\n\nbest quality")


class PresetStylesTests(unittest.TestCase):
    def setUp(self):
        self.data_dir = make_data_dir()

    def test_round_with_two_and_three_characters(self):
        self.assertEqual(
            build(self.data_dir, chars("Alice", "Bob"), "(", ")"),
            "First: (alice tags).\nSecond: (bob tags).")
        self.assertEqual(
            build(self.data_dir, chars("Alice", "Bob", "Cara"), "(", ")"),
            "First: (alice tags).\nSecond: (bob tags).\nThird: (cara tags).")

    def test_square_with_two_and_three_characters(self):
        self.assertEqual(
            build(self.data_dir, chars("Alice", "Bob"), "[", "]"),
            "First: [alice tags].\nSecond: [bob tags].")
        self.assertEqual(
            build(self.data_dir, chars("Alice", "Bob", "Cara"), "[", "]"),
            "First: [alice tags].\nSecond: [bob tags].\nThird: [cara tags].")

    def test_pipe_with_two_and_three_characters(self):
        self.assertEqual(
            build(self.data_dir, chars("Alice", "Bob"), "|", "|"),
            "First: |alice tags|.\nSecond: |bob tags|.")
        self.assertEqual(
            build(self.data_dir, chars("Alice", "Bob", "Cara"), "|", "|"),
            "First: |alice tags|.\nSecond: |bob tags|.\nThird: |cara tags|.")

    def test_each_settings_mode_reaches_the_prompt(self):
        expected = {
            "round": "First: (alice tags).\nSecond: (bob tags).",
            "square": "First: [alice tags].\nSecond: [bob tags].",
            "pipe": "First: |alice tags|.\nSecond: |bob tags|.",
        }
        for mode, text in expected.items():
            self.assertEqual(
                standard(self.data_dir, chars("Alice", "Bob"),
                         {"multi_char_wrapper": mode}),
                text, mode)


class WrapperContentTests(unittest.TestCase):
    def setUp(self):
        self.data_dir = make_data_dir()

    def test_outfit_is_inside_the_pair(self):
        valid = chars("Alice", "Bob")
        valid[0]["outfit_selection"] = "Canon 1"
        self.assertEqual(
            build(self.data_dir, valid, "(", ")"),
            "First: (alice tags, red dress).\nSecond: (bob tags).")

    def test_shared_outfit_is_inside_the_pair(self):
        _write(os.path.join(self.data_dir, "outfits", "Uniform.txt"), "school uniform")
        valid = chars("Alice", "Bob")
        valid[0]["outfit_selection"] = "Uniform"
        self.assertEqual(
            build(self.data_dir, valid, "(", ")"),
            "First: (alice tags, school uniform).\nSecond: (bob tags).")

    def test_one_character_is_never_wrapped(self):
        valid = chars("Alice")
        valid[0]["outfit_selection"] = "Canon 1"
        self.assertEqual(build(self.data_dir, valid, "(", ")"),
                         "alice tags, red dress.")

    def test_existing_period_moves_outside_the_pair(self):
        self.assertEqual(
            build(self.data_dir, chars("Cara", "Bob"), "(", ")"),
            "First: (cara tags).\nSecond: (bob tags).")

    def test_custom_pair_reaches_the_prompt(self):
        settings = {
            "multi_char_wrapper": "custom",
            "multi_char_wrapper_prefix": "<",
            "multi_char_wrapper_suffix": ">",
        }
        self.assertEqual(
            standard(self.data_dir, chars("Alice", "Bob"), settings),
            "First: <alice tags>.\nSecond: <bob tags>.")


class EdgeCaseTests(unittest.TestCase):
    def setUp(self):
        self.data_dir = make_data_dir()

    def test_no_characters_is_empty(self):
        self.assertEqual(build(self.data_dir, [], "(", ")"), "")
        self.assertEqual(standard(self.data_dir, [], {"multi_char_wrapper": "round"}), "")

    def test_missing_character_file_never_emits_an_empty_pair(self):
        out = build(self.data_dir, chars("Ghost", "Bob"), "(", ")")
        self.assertNotIn("()", out)
        self.assertEqual(out, "First: \nSecond: (bob tags).")

    def test_blank_outfit_selection_is_ignored(self):
        valid = chars("Alice", "Bob")
        valid[0]["outfit_selection"] = "None"
        self.assertEqual(
            build(self.data_dir, valid, "[", "]"),
            "First: [alice tags].\nSecond: [bob tags].")

    def test_custom_template_output_is_untouched(self):
        # generate_custom_prompt has no wrapper parameters at all: the
        # feature is deliberately Standard-only.
        text = "[Name 1]: [Description 1], wearing [Outfit 1]."
        out = generate_custom_prompt(
            text,
            {1: "Alice"},
            {1: "alice tags"},
            {1: "red dress"},
            "", "", "")
        self.assertEqual(out, "Alice: alice tags, wearing red dress.")
        self.assertNotIn("(", out)
        self.assertNotIn("[", out)


if __name__ == "__main__":
    unittest.main()
