"""Session 78 — the marker engine and the paragraph view (D49-D51).

Pure strings, no Qt. The contract:

- `generate_standard_paragraphs` and `generate_standard_prompt` are the
  same text (the latter is a join), so the LLM view can never drift from
  what the Builder shows;
- markers sit outside the assembly wrappers, one pair per paragraph,
  never around an empty block;
- stripping is by exact match, longest marker first, and leaves the
  original prompt behind;
- verification compares whitespace-normalised content of the applied
  `verify` pairs with the original block; missing or changed pairs are
  reported, never raised;
- a lost wrapper string is reported as an issue.

Run:  python -m pytest tests/test_llm_markers_session78.py -q
"""
import os
import shutil
import tempfile
import unittest

from backend.constants import LLM_SCOPES
from backend.file_manager import save_library_meta
from backend.llm_text import (
    build_llm_view,
    marker_fragments,
    normalize_markers,
    strip_markers,
    verify_locked,
    wrapper_count_issues,
)
from backend.prompt_builder import (
    generate_standard_paragraphs,
    generate_standard_prompt,
)

ORDER = ["style", "characters", "scenario", "tools"]
CO = ("character_outfit", "character", "outfit")


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


def _rows(*items):
    return [{"scope": scope, "prefix": prefix, "suffix": suffix}
            for scope, prefix, suffix in items]


def _markers(*items):
    """`_markers(("style", "[S]", "[/S]", True))` -> normalized rows."""
    rows = []
    for item in items:
        row = {"scope": item[0], "prefix": item[1], "suffix": item[2]}
        if len(item) > 3:
            row["verify"] = item[3]
        rows.append(row)
    return rows


class Fixture(unittest.TestCase):
    def setUp(self):
        self.data_dir = tempfile.mkdtemp(prefix="pf_s78_markers_")
        self.addCleanup(shutil.rmtree, self.data_dir, True)
        _write(os.path.join(self.data_dir, "characters", "Alice.txt"),
               "alice tags")
        _write(os.path.join(self.data_dir, "characters", "Bob.txt"),
               "bob tags")
        _write(os.path.join(self.data_dir, "outfits", "Alice_Canon_1.txt"),
               "red dress")
        _write(os.path.join(self.data_dir, "styles", "Anime.txt"),
               "anime style")
        _write(os.path.join(self.data_dir, "scenarios", "Beach.txt"),
               "on a beach")
        _write(os.path.join(self.data_dir, "tools", "Quality.txt"),
               "best quality")
        _write(os.path.join(self.data_dir, "tools", "Cinematic.txt"),
               "cinematic lighting")
        save_library_meta(self.data_dir, "tools", "Quality", force_first=True)

    def chars(self, count=2, outfit=None):
        names = ["Alice", "Bob"]
        return [{"char_name": names[index],
                 "outfit_selection": outfit if index == 0 else ""}
                for index in range(count)]

    def paragraphs(self, count=2, wrappers=None, blocks=True):
        return generate_standard_paragraphs(
            self.data_dir,
            "Anime" if blocks else "None",
            self.chars(count, outfit="Canon 1" if blocks else None),
            "Beach" if blocks else "None",
            ["Quality", "Cinematic"] if blocks else [],
            ORDER,
            wrappers=wrappers)

    def prompt(self, count=2, wrappers=None, blocks=True):
        return generate_standard_prompt(
            self.data_dir,
            "Anime" if blocks else "None",
            self.chars(count, outfit="Canon 1" if blocks else None),
            "Beach" if blocks else "None",
            ["Quality", "Cinematic"] if blocks else [],
            ORDER,
            wrappers=wrappers)


class ParagraphTests(Fixture):
    def test_join_is_the_prompt_byte_for_byte(self):
        wrapper_sets = [
            None, [],
            _rows(("character_outfit", "(", ")")),
            _rows(("style", "<s>", "</s>"), ("character", "<c>", "</c>"),
                  ("tools", "<t>", "</t>")),
        ]
        for wrappers in wrapper_sets:
            for count in (0, 1, 2):
                for blocks in (True, False):
                    paragraphs = self.paragraphs(count, wrappers, blocks)
                    self.assertEqual(
                        "\n\n".join(text for _scopes, text in paragraphs),
                        self.prompt(count, wrappers, blocks),
                        f"count={count} blocks={blocks} wrappers={wrappers}")

    def test_order_and_scopes(self):
        paragraphs = self.paragraphs()
        scopes = [item[0] for item in paragraphs]
        self.assertEqual(scopes, [("tools",), ("style",), CO,
                                  ("scenario",), ("tools",)])
        self.assertTrue(paragraphs[0][1].startswith("best quality"))
        self.assertTrue(paragraphs[1][1].startswith("anime style"))
        self.assertTrue(paragraphs[2][1].startswith("First: alice tags"))
        self.assertTrue(paragraphs[3][1].startswith("on a beach"))
        self.assertEqual(paragraphs[4][1], "cinematic lighting")

    def test_empty_blocks_are_absent(self):
        paragraphs = self.paragraphs(count=0, blocks=False)
        self.assertEqual([scopes for scopes, _text in paragraphs], [])
        self.assertEqual(self.prompt(count=0, blocks=False), "")

    def test_wrappers_are_applied_by_the_builder(self):
        wrappers = _rows(("style", "<s>", "</s>"),
                         ("character_outfit", "[", "]"))
        paragraphs = self.paragraphs(wrappers=wrappers)
        by_scope = {scopes[0]: text for scopes, text in paragraphs}
        self.assertEqual(by_scope["style"],
                         "<s>anime style, a scene of 2 characters</s>")
        self.assertIn("First: [alice tags, red dress].",
                      by_scope["character_outfit"])


class ViewTests(Fixture):
    ALL_MARKERS = _markers(("style", "[STYLE]", "[/STYLE]"),
                           ("character_outfit", "[CHAR]", "[/CHAR]"),
                           ("scenario", "[SCENE]", "[/SCENE]"),
                           ("tools", "[TOOL]", "[/TOOL]"))

    def test_no_markers_is_the_prompt(self):
        paragraphs = self.paragraphs()
        self.assertEqual(build_llm_view(paragraphs),
                         self.prompt())
        self.assertEqual(build_llm_view(paragraphs, []),
                         self.prompt())

    def test_markers_wrap_each_block(self):
        self.assertEqual(
            build_llm_view(self.paragraphs(), self.ALL_MARKERS),
            "[TOOL]best quality[/TOOL]"
            "\n\n[STYLE]anime style, a scene of 2 characters[/STYLE]"
            "\n\n[CHAR]First: alice tags, red dress.\nSecond: bob tags.[/CHAR]"
            "\n\n[SCENE]on a beach[/SCENE]"
            "\n\n[TOOL]cinematic lighting[/TOOL]")

    def test_markers_sit_outside_the_assembly_wrappers(self):
        wrappers = _rows(("style", "<s>", "</s>"))
        view = build_llm_view(
            self.paragraphs(wrappers=wrappers),
            _markers(("style", "[S]", "[/S]")))
        self.assertIn("[S]<s>anime style", view)
        self.assertIn("</s>[/S]", view)

    def test_character_outfit_wins_over_character(self):
        markers = _markers(("character", "[C]", "[/C]"),
                           ("character_outfit", "[CO]", "[/CO]"))
        view = build_llm_view(self.paragraphs(), markers)
        self.assertIn("[CO]First: alice tags", view)
        self.assertNotIn("[C]First", view)

    def test_character_marker_alone_wraps_the_line(self):
        view = build_llm_view(self.paragraphs(),
                              _markers(("character", "[C]", "[/C]")))
        self.assertIn("[C]First: alice tags, red dress.\nSecond: bob tags.[/C]",
                      view)

    def test_outfit_marker_alone_wraps_the_line(self):
        view = build_llm_view(self.paragraphs(),
                              _markers(("outfit", "[O]", "[/O]")))
        self.assertIn("[O]First: alice tags, red dress.", view)

    def test_half_a_marker_is_applied_as_that_half(self):
        view = build_llm_view(self.paragraphs(),
                              _markers(("scenario", "<scene>", "")))
        self.assertIn("<scene>on a beach", view)

    def test_empty_paragraphs_are_not_marked(self):
        view = build_llm_view(
            [("style", "   "), ("scenario", "text")],
            _markers(("style", "[S]", "[/S]"), ("scenario", "[X]", "[/X]")))
        self.assertEqual(view, "[X]text[/X]")

    def test_wrappers_argument_is_not_applied_twice(self):
        wrappers = _rows(("style", "<s>", "</s>"))
        paragraphs = self.paragraphs(wrappers=wrappers)
        self.assertEqual(build_llm_view(paragraphs, [], wrappers=wrappers),
                         build_llm_view(paragraphs, []))
        self.assertEqual(build_llm_view(paragraphs, [], wrappers=wrappers).count("<s>"),
                         1)


class NormalizeMarkerTests(unittest.TestCase):
    def test_garbage_is_dropped(self):
        self.assertEqual(normalize_markers(None), [])
        self.assertEqual(normalize_markers("x"), [])
        self.assertEqual(normalize_markers([None, 3, "x", []]), [])

    def test_scope_rules(self):
        rows = normalize_markers([
            {"scope": " Style ", "prefix": "<s>", "suffix": "</s>"},
            {"scope": "banana", "prefix": "<b>", "suffix": "</b>"},
            {"scope": "style", "prefix": "<other>", "suffix": "</other>"},
        ])
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["scope"], "style")
        self.assertEqual(rows[0]["prefix"], "<s>")

    def test_blank_rows_are_dropped(self):
        self.assertEqual(normalize_markers([
            {"scope": "style", "prefix": "", "suffix": None}]), [])

    def test_verify_is_a_real_boolean(self):
        rows = normalize_markers([
            {"scope": "style", "prefix": "<", "suffix": ">", "verify": True},
            {"scope": "scenario", "prefix": "<", "suffix": ">", "verify": "true"},
            {"scope": "tools", "prefix": "<", "suffix": ">", "verify": "false"},
            {"scope": "outfit", "prefix": "<", "suffix": ">", "verify": "yes"},
        ])
        self.assertEqual([row["verify"] for row in rows], [True, True, False, True])

    def test_all_six_scopes_are_accepted(self):
        for scope in LLM_SCOPES:
            rows = normalize_markers([{"scope": scope, "prefix": "<",
                                       "suffix": ">"}])
            self.assertEqual(len(rows), 1, scope)


class StripTests(Fixture):
    MARKERS = ViewTests.ALL_MARKERS

    def test_stripping_the_view_returns_the_prompt(self):
        paragraphs = self.paragraphs()
        view = build_llm_view(paragraphs, self.MARKERS)
        self.assertEqual(strip_markers(view, self.MARKERS), self.prompt())

    def test_every_occurrence_is_removed(self):
        text = "a [X] b [X] c [/X] d [/X]"
        markers = _markers(("style", "[X]", "[/X]"))
        self.assertEqual(strip_markers(text, markers), "a  b  c  d")

    def test_no_markers_returns_the_text_tidied(self):
        # Trailing spaces per line and the ends are tidied; a leading
        # space inside a line is content and stays.
        self.assertEqual(strip_markers("  a \r\n b  \r\n\r\n\r\n"), "a\n b")

    def test_longest_marker_string_wins(self):
        markers = _markers(("style", "[[X]]", ""), ("scenario", "[[X]", ""))
        self.assertEqual(strip_markers("[[X]]start", markers), "start")
        markers = _markers(("style", "[[X]", ""), ("scenario", "[[X]]", ""))
        self.assertEqual(strip_markers("[[X]]start", markers), "start")

    def test_one_string_used_as_prefix_and_suffix(self):
        markers = _markers(("tools", "||", "||"))
        self.assertEqual(strip_markers("||a, b||", markers), "a, b")

    def test_empty_halves_are_ignored(self):
        markers = _markers(("style", "[S]", ""))
        self.assertEqual(strip_markers("[S]text", markers), "text")
        self.assertEqual(strip_markers("[S]text", []), "[S]text")

    def test_fragments(self):
        self.assertEqual(marker_fragments("ok [LOCK]", _markers(("style", "[LOCK]", "[/LOCK]"))),
                         ["[LOCK]"])
        self.assertEqual(marker_fragments("[LOCK hi", _markers(("style", "[LOCK]", "[/LOCK]"))),
                         ["LOCK"])
        self.assertEqual(marker_fragments("a | b",
                                          _markers(("style", "||", "||"))), [])
        self.assertEqual(marker_fragments("clean text",
                                          _markers(("style", "[LOCK]", "[/LOCK]"))),
                         [])
        self.assertEqual(marker_fragments("[LOCK] [LOCK]",
                                          _markers(("style", "[LOCK]", ""))),
                         ["[LOCK]"])


class VerifyTests(Fixture):
    def test_untouched_locked_text_passes(self):
        paragraphs = self.paragraphs()
        markers = _markers(("style", "[S]", "[/S]", True))
        view = build_llm_view(paragraphs, markers)
        result = verify_locked(view, paragraphs, markers)
        self.assertTrue(result.ok)
        self.assertEqual(result.checked, ("style",))
        self.assertEqual(result.missing, ())
        self.assertEqual(result.changed, ())

    def test_whitespace_and_line_breaks_are_ignored(self):
        paragraphs = [("style", "anime style,   a scene")]
        markers = _markers(("style", "[S]", "[/S]", True))
        answer = "[S]anime style,\r\n\r\n  a scene[/S]"
        self.assertTrue(verify_locked(answer, paragraphs, markers).ok)

    def test_changed_text_is_reported(self):
        paragraphs = [("style", "anime style")]
        markers = _markers(("style", "[S]", "[/S]", True))
        result = verify_locked("[S]anime style, extra[/S]", paragraphs, markers)
        self.assertFalse(result.ok)
        self.assertEqual(result.changed, ("style",))

    def test_missing_pair_is_reported(self):
        paragraphs = [("style", "anime style")]
        markers = _markers(("style", "[S]", "[/S]", True))
        result = verify_locked("anime style", paragraphs, markers)
        self.assertFalse(result.ok)
        self.assertEqual(result.missing, ("style",))

    def test_non_verify_markers_are_not_checked(self):
        paragraphs = [("style", "anime style")]
        markers = _markers(("style", "[S]", "[/S]", False))
        result = verify_locked("[S]something else[/S]", paragraphs, markers)
        self.assertTrue(result.ok)
        self.assertEqual(result.checked, ())

    def test_a_marker_for_an_absent_scope_is_ignored(self):
        paragraphs = [("scenario", "on a beach")]
        markers = _markers(("style", "[S]", "[/S]", True))
        result = verify_locked("", paragraphs, markers)
        self.assertTrue(result.ok)
        self.assertEqual(result.checked, ())

    def test_half_filled_verify_row_is_ignored(self):
        paragraphs = [("style", "anime style")]
        markers = _markers(("style", "[S]", "", True))
        result = verify_locked("[S]anime style", paragraphs, markers)
        self.assertTrue(result.ok)
        self.assertEqual(result.checked, ())

    def test_several_scopes_report_separately(self):
        paragraphs = [("style", "one"), ("scenario", "two")]
        markers = _markers(("style", "[S]", "[/S]", True),
                           ("scenario", "[C]", "[/C]", True))
        result = verify_locked("[S]one[/S] [C]changed[/C]", paragraphs, markers)
        self.assertFalse(result.ok)
        self.assertEqual(result.checked, ("style", "scenario"))
        self.assertEqual(result.changed, ("scenario",))
        result = verify_locked("[S]one[/S]", paragraphs, markers)
        self.assertEqual(result.missing, ("scenario",))

    def test_repeated_scope_occurrences_are_joined(self):
        paragraphs = [("tools", "best quality"), ("tools", "cinematic")]
        markers = _markers(("tools", "[T]", "[/T]", True))
        result = verify_locked("[T]best quality[/T]\n\n[T]cinematic[/T]",
                               paragraphs, markers)
        self.assertTrue(result.ok)
        self.assertEqual(result.checked, ("tools",))

    def test_character_outfit_pair_is_verified_as_the_line(self):
        paragraphs = self.paragraphs()
        markers = _markers(("character_outfit", "[CHAR]", "[/CHAR]", True))
        view = build_llm_view(paragraphs, markers)
        self.assertTrue(verify_locked(view, paragraphs, markers).ok)
        changed = view.replace("red dress", "blue coat")
        self.assertEqual(verify_locked(changed, paragraphs, markers).changed,
                         ("character_outfit",))


class WrapperCountTests(unittest.TestCase):
    ROWS = _rows(("style", "<s>", "</s>"), ("scenario", "[", "]"))

    def test_no_loss_is_no_issue(self):
        self.assertEqual(wrapper_count_issues("<s>a</s> [b]", "<s>a</s> [b]",
                                              self.ROWS), [])

    def test_lost_halves_are_reported(self):
        issues = wrapper_count_issues("<s>a</s> [b]", "a b", self.ROWS)
        self.assertEqual(
            [(issue.scope, issue.value, issue.expected, issue.actual)
             for issue in issues],
            [("style", "<s>", 1, 0), ("style", "</s>", 1, 0),
             ("scenario", "[", 1, 0), ("scenario", "]", 1, 0)])

    def test_a_partial_loss_counts_as_a_loss(self):
        issues = wrapper_count_issues("<s>a</s> [b] [c]",
                                      "<s>a</s> b [c]", self.ROWS)
        self.assertEqual([(issue.value, issue.expected, issue.actual)
                          for issue in issues],
                         [("[", 2, 1), ("]", 2, 1)])

    def test_empty_halves_and_junk_are_ignored(self):
        rows = [{"scope": "style", "prefix": "", "suffix": ""}, None, "x"]
        self.assertEqual(wrapper_count_issues("text", "text", rows), [])

    def test_more_occurrences_than_expected_is_fine(self):
        self.assertEqual(
            wrapper_count_issues("<s>a</s>", "<s>a</s> <s>b</s>", self.ROWS), [])


if __name__ == "__main__":
    unittest.main()
