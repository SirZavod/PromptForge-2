"""Session 76 — answer cleaning and sanity checks (D44/D45).

Run:
    python -m pytest tests/test_llm_text_session76.py -q
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from backend.constants import (
    LLM_CLEANING_STRIP_THINK,
    LLM_CLEANING_UNDERSCORES,
    LLM_WARN_CUT_OFF,
    LLM_WARN_REPEATED_TAGS,
)
from backend.llm_text import (
    clean_answer,
    clean_underscores,
    looks_cut_off,
    repeated_tag_stats,
    strip_code_fences,
    strip_think_blocks,
    strip_wrapping_quotes,
    validate_answer,
)


class TestThinkBlocks(unittest.TestCase):
    def test_closed_block_is_removed(self):
        text = "Hello <think>\nsecret\n</think > world"
        self.assertEqual(strip_think_blocks(text), "Hello world")

    def test_unclosed_block_drops_everything_after_it(self):
        self.assertEqual(strip_think_blocks("answer <think more"), "answer ")

    def test_tag_names_are_case_insensitive(self):
        self.assertEqual(strip_think_blocks("<THINK>x</THINK>kept"), "kept")

    def test_thinking_and_reasoning_names_are_handled(self):
        self.assertEqual(
            strip_think_blocks("<thinking>x</thinking>A<reasoning>y</reasoning>B"),
            "AB")

    def test_plain_text_is_untouched(self):
        self.assertEqual(strip_think_blocks("1girl, solo"), "1girl, solo")


class TestFences(unittest.TestCase):
    def test_multiline_fence_is_unwrapped(self):
        self.assertEqual(strip_code_fences("```\ntag1, tag2\n```"),
                         "tag1, tag2")

    def test_language_marker_is_dropped(self):
        self.assertEqual(strip_code_fences("```text\ntag1\n```"), "tag1")

    def test_inline_fence_is_unwrapped(self):
        self.assertEqual(strip_code_fences("```tag1, tag2```"),
                         "tag1, tag2")


class TestQuotes(unittest.TestCase):
    def test_straight_quotes_are_removed(self):
        self.assertEqual(strip_wrapping_quotes('"tag1, tag2"'),
                         "tag1, tag2")

    def test_single_quotes_are_removed(self):
        self.assertEqual(strip_wrapping_quotes("'tag1, tag2'"),
                         "tag1, tag2")

    def test_typographic_quotes_are_removed(self):
        self.assertEqual(strip_wrapping_quotes("\u201ctag1\u201d"), "tag1")
        self.assertEqual(strip_wrapping_quotes("\u00abtag1\u00bb"), "tag1")

    def test_inner_quotes_are_not_stripped(self):
        text = '"tag1", "tag2"'
        self.assertEqual(strip_wrapping_quotes(text), text)

    def test_double_wrapped_quotes_are_stripped(self):
        self.assertEqual(strip_wrapping_quotes('""tag""'), "tag")


class TestUnderscores(unittest.TestCase):
    def test_underscores_become_spaces(self):
        self.assertEqual(clean_underscores("long_hair, blue_eyes"),
                         "long hair, blue eyes")

    def test_repeated_spaces_collapse(self):
        self.assertEqual(clean_underscores("a__b"), "a b")


class TestCleanAnswer(unittest.TestCase):
    def test_default_pipeline_keeps_underscores(self):
        self.assertEqual(clean_answer("```\n\"long_hair\"\n```"),
                         "long_hair")

    def test_all_options_together(self):
        text = "```\n\"long_hair, blue_eyes\"\n```"
        self.assertEqual(
            clean_answer(text, {LLM_CLEANING_UNDERSCORES: True}),
            "long hair, blue eyes")

    def test_think_is_always_stripped(self):
        text = "<think x>hidden</think >visible"
        self.assertEqual(clean_answer(text, {LLM_CLEANING_STRIP_THINK: False}),
                         "visible")

    def test_think_only_answer_becomes_empty(self):
        self.assertEqual(clean_answer("<think still thinking"), "")

    def test_plain_answer_is_preserved(self):
        text = "1girl, solo, long hair\nsoft light, depth of field"
        self.assertEqual(clean_answer(text), text)


class TestRepeatedTags(unittest.TestCase):
    def test_stats_are_case_insensitive(self):
        ratio, tag, count, total = repeated_tag_stats("a, A, b, c")
        self.assertEqual((ratio, tag, count, total), (0.5, "a", 2, 4))

    def test_empty_text(self):
        self.assertEqual(repeated_tag_stats(""), (0.0, "", 0, 0))

    def test_warning_at_the_threshold(self):
        text = "x, x, x, x, a, b, c, d"
        check = validate_answer(text)
        self.assertIn(LLM_WARN_REPEATED_TAGS, check.warnings)

    def test_short_answer_does_not_warn(self):
        check = validate_answer("x, x, y")
        self.assertNotIn(LLM_WARN_REPEATED_TAGS, check.warnings)


class TestCutOff(unittest.TestCase):
    def test_trailing_comma(self):
        self.assertTrue(looks_cut_off("1girl, solo,"))

    def test_open_bracket(self):
        self.assertTrue(looks_cut_off("1girl (solo"))

    def test_dangling_connector(self):
        self.assertTrue(looks_cut_off("a scene of"))

    def test_odd_quote(self):
        self.assertTrue(looks_cut_off('he said "hi'))

    def test_trailing_dash_and_ellipsis(self):
        self.assertTrue(looks_cut_off("tag1 -"))
        self.assertTrue(looks_cut_off("tag1\u2026"))

    def test_normal_tag_list_is_fine(self):
        self.assertFalse(looks_cut_off("1girl, solo, long hair, smile"))
        self.assertFalse(looks_cut_off("1girl, solo, long hair, smile."))
        self.assertFalse(looks_cut_off("1girl (solo), smile"))

    def test_warning_is_set_for_a_cut_off_answer(self):
        check = validate_answer("1girl, solo,")
        self.assertIn(LLM_WARN_CUT_OFF, check.warnings)


class TestValidate(unittest.TestCase):
    def test_empty_answer_is_an_error_flag(self):
        check = validate_answer("   \n ")
        self.assertTrue(check.empty)
        self.assertEqual(check.warnings, ())

    def test_normal_answer_has_no_warnings(self):
        check = validate_answer(
            "1girl, solo, long hair, blue eyes, gentle smile, "
            "window light, depth of field")
        self.assertFalse(check.empty)
        self.assertEqual(check.warnings, ())


if __name__ == "__main__":
    unittest.main()
