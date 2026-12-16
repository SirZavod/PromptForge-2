"""Session 78 — the Enhance state machine and the D50 view decision.

Pure state, no Qt. Covers:

- `normalize_for_compare` / `texts_equal`: CRLF, trailing spaces, the ends;
- `should_use_llm_view`: only an untouched generated prompt counts;
- `EnhanceState`: Enhance -> Undo -> Enhance, a hand edit in between,
  Regenerate keeps the original source, `note_generated` resets Undo,
  `finish` without `start`, `cancel`, and a `build_view` that returns
  nothing usable.

Run:  python -m pytest tests/test_llm_enhance_session78.py -q
"""
import unittest

from backend.llm_enhance import (
    EnhanceRequest,
    EnhanceState,
    normalize_for_compare,
    should_use_llm_view,
    texts_equal,
)

GENERATED = "anime style\n\nFirst: alice tags."
VIEW = "[STYLE]anime style[/STYLE]\n\n[CHAR]First: alice tags.[/CHAR]"
ENHANCED = "anime style, soft light\n\nFirst: alice tags, red dress."


class CompareTests(unittest.TestCase):
    def test_line_endings_do_not_matter(self):
        self.assertTrue(texts_equal("a\nb", "a\r\nb"))
        self.assertTrue(texts_equal("a\rb", "a\nb"))

    def test_trailing_spaces_and_ends_do_not_matter(self):
        self.assertTrue(texts_equal("a   \nb\t\n", "\n a\nb"))
        self.assertTrue(texts_equal("  text  ", "text"))

    def test_real_differences_still_matter(self):
        self.assertFalse(texts_equal("a b", "a  b"))
        self.assertFalse(texts_equal("a\nb", "a\n\nb"))
        self.assertFalse(texts_equal("text", "text!"))

    def test_non_strings_are_empty(self):
        self.assertEqual(normalize_for_compare(None), "")
        self.assertEqual(normalize_for_compare(42), "")
        self.assertTrue(texts_equal(None, ""))
        self.assertTrue(texts_equal(None, 7))

    def test_normalize_keeps_inner_spacing_and_line_structure(self):
        # Only trailing whitespace and the ends are ignored; a leading
        # space inside a line and a double space inside a line stay.
        self.assertEqual(normalize_for_compare(" a  b \r\n\r\n c "),
                         "a  b\n\n c")


class ViewDecisionTests(unittest.TestCase):
    def test_untouched_generated_text_uses_the_view(self):
        self.assertTrue(should_use_llm_view(GENERATED, GENERATED))
        self.assertTrue(should_use_llm_view(GENERATED + "\r\n", GENERATED))
        self.assertTrue(should_use_llm_view(GENERATED.replace("\n", "\r\n"),
                                            GENERATED))

    def test_hand_edited_text_does_not(self):
        self.assertFalse(should_use_llm_view(GENERATED + " extra", GENERATED))
        self.assertFalse(should_use_llm_view("something else", GENERATED))

    def test_missing_or_empty_baseline_never_matches(self):
        self.assertFalse(should_use_llm_view("", ""))
        self.assertFalse(should_use_llm_view("text", ""))
        self.assertFalse(should_use_llm_view("   ", "   "))
        self.assertFalse(should_use_llm_view("text", None))


class RequestShapeTests(unittest.TestCase):
    def test_request_fields(self):
        request = EnhanceRequest(text="sent", source="kept", used_llm_view=True)
        self.assertEqual(request.text, "sent")
        self.assertEqual(request.source, "kept")
        self.assertTrue(request.used_llm_view)
        with self.assertRaises(Exception):
            request.text = "other"


class StateTests(unittest.TestCase):
    def setUp(self):
        self.state = EnhanceState()

    def test_fresh_state(self):
        self.assertFalse(self.state.can_undo)
        self.assertIsNone(self.state.undo())
        self.assertEqual(self.state.source_text, "")
        self.assertEqual(self.state.result_text, "")

    def test_plain_text_goes_as_it_is(self):
        self.state.note_generated(GENERATED)
        request = self.state.start("hand written text")
        self.assertEqual(request.text, "hand written text")
        self.assertEqual(request.source, "hand written text")
        self.assertFalse(request.used_llm_view)

    def test_generated_text_uses_the_view(self):
        self.state.note_generated(GENERATED)
        request = self.state.start(GENERATED, build_view=lambda: VIEW)
        self.assertEqual(request.text, VIEW)
        self.assertEqual(request.source, GENERATED)
        self.assertTrue(request.used_llm_view)

    def test_no_build_view_means_plain_text(self):
        self.state.note_generated(GENERATED)
        request = self.state.start(GENERATED)
        self.assertEqual(request.text, GENERATED)
        self.assertFalse(request.used_llm_view)

    def test_build_view_returning_nothing_falls_back(self):
        self.state.note_generated(GENERATED)
        for builder in (lambda: "", lambda: "   ", lambda: None, lambda: 5):
            request = self.state.start(GENERATED, build_view=builder)
            self.assertEqual(request.text, GENERATED)
            self.assertFalse(request.used_llm_view)

    def test_finish_makes_undo_available(self):
        self.state.note_generated(GENERATED)
        self.state.start(GENERATED, build_view=lambda: VIEW)
        self.assertEqual(self.state.finish(ENHANCED), ENHANCED)
        self.assertTrue(self.state.can_undo)
        self.assertEqual(self.state.source_text, GENERATED)
        self.assertEqual(self.state.result_text, ENHANCED)

    def test_undo_restores_the_source_once(self):
        self.state.note_generated(GENERATED)
        self.state.start(GENERATED)
        self.state.finish(ENHANCED)
        self.assertEqual(self.state.undo(), GENERATED)
        self.assertFalse(self.state.can_undo)
        self.assertIsNone(self.state.undo())
        self.assertEqual(self.state.result_text, "")

    def test_enhance_undo_enhance(self):
        self.state.note_generated(GENERATED)
        self.state.start(GENERATED)
        self.state.finish(ENHANCED)
        self.assertEqual(self.state.undo(), GENERATED)
        request = self.state.start(GENERATED, build_view=lambda: VIEW)
        self.assertEqual(request.text, VIEW)
        self.assertTrue(request.used_llm_view)

    def test_second_enhance_on_the_result_redoes_the_original(self):
        self.state.note_generated(GENERATED)
        self.state.start(GENERATED, build_view=lambda: VIEW)
        self.state.finish(ENHANCED)
        # The field now shows the result; pressing Enhance again must not
        # feed the model its own output.
        request = self.state.start(ENHANCED, build_view=lambda: VIEW)
        self.assertEqual(request.source, GENERATED)
        self.assertEqual(request.text, VIEW)
        self.state.finish("third text")
        self.assertEqual(self.state.undo(), GENERATED)

    def test_hand_edit_between_requests_becomes_the_source(self):
        self.state.note_generated(GENERATED)
        self.state.start(GENERATED)
        self.state.finish(ENHANCED)
        self.state.start("my own edit")
        self.state.finish("answer")
        self.assertEqual(self.state.undo(), "my own edit")

    def test_note_generated_clears_undo(self):
        self.state.note_generated(GENERATED)
        self.state.start(GENERATED)
        self.state.finish(ENHANCED)
        self.state.note_generated("fresh prompt")
        self.assertFalse(self.state.can_undo)
        self.assertIsNone(self.state.undo())
        self.assertEqual(self.state.last_generated_text, "fresh prompt")

    def test_reset_forgets_everything(self):
        self.state.note_generated(GENERATED)
        self.state.start(GENERATED)
        self.state.finish(ENHANCED)
        self.state.reset()
        self.assertFalse(self.state.can_undo)
        self.assertIsNone(self.state.undo())
        self.assertEqual(self.state.last_generated_text, "")
        request = self.state.start(GENERATED)
        self.assertFalse(request.used_llm_view)

    def test_finish_without_start_keeps_undo_off(self):
        self.state.note_generated(GENERATED)
        self.assertEqual(self.state.finish("answer"), "answer")
        self.assertFalse(self.state.can_undo)
        self.assertIsNone(self.state.undo())
        self.assertEqual(self.state.result_text, "answer")

    def test_cancel_keeps_the_shown_state(self):
        self.state.note_generated(GENERATED)
        self.state.start(GENERATED)
        self.state.finish(ENHANCED)
        self.state.start("another")
        self.state.cancel()
        self.assertTrue(self.state.can_undo)
        self.assertEqual(self.state.undo(), GENERATED)
        # A late answer after a cancel must not become undoable.
        self.state.finish("late")
        self.assertFalse(self.state.can_undo)

    def test_non_string_inputs_are_tolerated(self):
        self.state.note_generated(None)
        self.assertEqual(self.state.last_generated_text, "")
        request = self.state.start(None)
        self.assertEqual(request.text, "")
        self.assertEqual(self.state.finish(None), "")
        self.assertEqual(self.state.source_text, "")
        self.assertTrue(self.state.can_undo)
        self.assertEqual(self.state.undo(), "")

    def test_texts_equal_used_by_the_state(self):
        self.state.note_generated(GENERATED)
        self.state.start(GENERATED, build_view=lambda: VIEW)
        self.state.finish(ENHANCED)
        # CRLF from the field still counts as "showing the result".
        request = self.state.start(ENHANCED.replace("\n", "\r\n"),
                                   build_view=lambda: VIEW)
        self.assertEqual(request.source, GENERATED)


if __name__ == "__main__":
    unittest.main()
