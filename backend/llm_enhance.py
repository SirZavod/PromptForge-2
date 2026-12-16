"""Enhance state machine (Session 78, D50/D52).

Pure state, no Qt: the Builder (S81) owns one `EnhanceState`, calls
`note_generated` where it currently finishes "Generate prompt and copy",
`start` when Enhance is clicked and `finish` when the answer arrives.
Undo is one level: after a result is shown, `undo()` gives the previous
source text back and disables itself (D52). Enhance never touches the
clipboard.

`start` also answers the D50 question — was the Positive box last
produced by the Builder, so should the request be the rebuilt "LLM
view"? — without knowing how a view is built: the caller passes a
`build_view` callable and gets `used_llm_view` back.

The comparison ignores CRLF, trailing spaces on each line and the text's
ends (D50), because the field and the generated text travel through Qt,
the clipboard and JSON with different newline handling.
"""
from dataclasses import dataclass, field


def normalize_for_compare(text):
    """D50 normalisation: CRLF -> LF, trailing spaces, the ends."""
    if not isinstance(text, str):
        return ""
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    lines = [line.rstrip() for line in text.split("\n")]
    return "\n".join(lines).strip()


def texts_equal(first, second):
    return normalize_for_compare(first) == normalize_for_compare(second)


def should_use_llm_view(current_text, last_generated_text):
    """True when the field still holds exactly what the Builder made.

    "Exactly" is the D50 comparison, so a generated prompt that came
    back with CRLF or a trailing newline still counts as untouched. An
    empty or missing generated text never matches: there is nothing to
    rebuild from.
    """
    if not isinstance(last_generated_text, str) or not last_generated_text.strip():
        return False
    return texts_equal(current_text, last_generated_text)


@dataclass(frozen=True)
class EnhanceRequest:
    """What Enhance decided to do for one click.

    `text` is what goes to the model, `source` is the text Undo will
    restore, and `used_llm_view` says whether markers are in `text`
    (D50) — the worker needs that to know whether to expect them back.
    """

    text: str
    source: str
    used_llm_view: bool


@dataclass
class EnhanceState:
    """One level of Enhance/Undo plus the generated-text baseline."""

    source_text: str = ""
    result_text: str = ""
    last_generated_text: str = ""
    _pending_source: str = field(default="", repr=False)
    _pending: bool = field(default=False, repr=False)
    _has_result: bool = field(default=False, repr=False)

    @property
    def can_undo(self):
        return self._has_result

    def reset(self):
        """Forgets everything, including the generated-text baseline."""
        self.source_text = ""
        self.result_text = ""
        self.last_generated_text = ""
        self._pending_source = ""
        self._pending = False
        self._has_result = False

    def note_generated(self, prompt_text):
        """`Generate prompt and copy` (D52): new baseline, no Undo.

        The new text becomes the candidate for the next LLM view; any
        earlier Enhance result is no longer undoable because the field
        was deliberately replaced.
        """
        self.source_text = ""
        self.result_text = ""
        self._pending_source = ""
        self._pending = False
        self._has_result = False
        self.last_generated_text = (prompt_text
                                    if isinstance(prompt_text, str) else "")

    def start(self, current_text, *, build_view=None):
        """Prepares one Enhance request from the field's current text.

        D52: the current text is the source, unless it still equals the
        last result — then the previous source is kept, so pressing
        Enhance twice redoes the original prompt instead of enhancing an
        already enhanced one. D50: when that source equals the last
        generated text and `build_view` is given, the rebuilt view (with
        markers) is sent instead; otherwise the source goes as it is.
        """
        current = current_text if isinstance(current_text, str) else ""
        if self._has_result and self.result_text \
                and texts_equal(current, self.result_text):
            source = self.source_text
        else:
            source = current

        text = source
        used_view = False
        if build_view is not None and should_use_llm_view(
                source, self.last_generated_text):
            view = build_view()
            if isinstance(view, str) and view.strip():
                text = view
                used_view = True

        self._pending_source = source
        self._pending = True
        return EnhanceRequest(text=text, source=source, used_llm_view=used_view)

    def finish(self, answer_text):
        """Commits an answer: result is shown, Undo becomes available.

        Without a preceding `start` there is no source to restore, so
        the result is stored but Undo stays off rather than restoring
        text that never existed.
        """
        result = answer_text if isinstance(answer_text, str) else ""
        pending = self._pending
        self.source_text = self._pending_source if pending else ""
        self.result_text = result
        self._has_result = pending
        self._pending = False
        self._pending_source = ""
        return result

    def cancel(self):
        """Drops a started request; the shown text and Undo stay as-is."""
        self._pending = False
        self._pending_source = ""

    def undo(self):
        """Restores the source and disables itself; None when impossible."""
        if not self._has_result:
            return None
        text = self.source_text
        self.source_text = ""
        self.result_text = ""
        self._pending_source = ""
        self._pending = False
        self._has_result = False
        return text
