"""Answer cleaning, the marker engine and sanity checks for Enhance
(Session 76, D44/D45; markers added in Session 78, D49/D50/D51).

Pure string functions: no Qt, no network, no file access. The worker
(S81) cleans the raw answer with `clean_answer`, strips the mode's
markers out of it and asks `validate_answer` whether to show a warning.
An empty answer is an error; everything else here is a warning that
never blocks the result (D45) — Undo is always one click away.

The marker engine is the LLM-only layer: `build_llm_view` puts the
mode's marker pairs around the already assembled paragraphs,
`strip_markers` removes them again from the answer, `verify_locked`
checks the text between a `verify` pair and `wrapper_count_issues`
reports assembly wrappers the answer lost. None of these strings ever
reach the Positive box or ComfyUI (D49).

`<think>` blocks are always stripped (D44), whatever the mode's
cleaning options say: the app does not depend on the user turning
thinking off in the model's template.
"""
import re
from collections import Counter
from dataclasses import dataclass

from backend.constants import (
    LLM_CLEANING_DEFAULTS,
    LLM_CLEANING_STRIP_FENCES,
    LLM_CLEANING_STRIP_QUOTES,
    LLM_CLEANING_UNDERSCORES,
    LLM_MARKER_PREFIX,
    LLM_MARKER_SCOPE,
    LLM_MARKER_SUFFIX,
    LLM_MARKER_VERIFY,
    LLM_REPEATED_TAG_MIN_TAGS,
    LLM_REPEATED_TAG_RATIO,
    LLM_SCOPES,
    LLM_WARN_CUT_OFF,
    LLM_WARN_REPEATED_TAGS,
)

# `think`, `thinking` and `reasoning` are the names small local models
# use in their templates. Tags may carry attributes and odd spacing.
_THINK_NAMES = r"(?:think|thinking|reasoning)"
_THINK_PAIR_RE = re.compile(
    rf"<\s*{_THINK_NAMES}\b[^<>]*>.*?<\s*/\s*{_THINK_NAMES}\s*>",
    re.IGNORECASE | re.DOTALL)
_THINK_OPEN_RE = re.compile(rf"<\s*{_THINK_NAMES}\b[^<>]*>", re.IGNORECASE)
# A generation can stop in the middle of the opening tag or right after
# its name, so an unclosed marker is matched without the closing ">".
_THINK_BARE_RE = re.compile(rf"<\s*{_THINK_NAMES}\b", re.IGNORECASE)
_THINK_CLOSE_RE = re.compile(rf"<\s*/\s*{_THINK_NAMES}\s*>", re.IGNORECASE)

_FENCE_BLOCK_RE = re.compile(r"```[^\n`]*\n(.*?)\n?[ \t]*```",
                             re.DOTALL)
_FENCE_INLINE_RE = re.compile(r"```([^\n]*?)```")
_FENCE_LINE_RE = re.compile(r"(?m)^[ \t]*```[^\n]*$")

_QUOTE_PAIRS = {
    '"': '"',
    "'": "'",
    "\u201c": "\u201d",   # “ ”
    "\u201e": "\u201c",   # „ “
    "\u00ab": "\u00bb",   # « »
    "\u300c": "\u300d",   # 「 」
    "\u300e": "\u300f",   # 『 』
}

_DANGLING_WORDS = {
    "and", "or", "of", "the", "a", "an", "with", "in", "on", "at", "to",
    "for", "from", "by", "as", "but", "that", "which", "into", "over",
}

_BRACKET_PAIRS = {"(": ")", "[": "]", "{": "}"}


# ------------------------------------------------------------------
# Cleaning steps
# ------------------------------------------------------------------
def strip_think_blocks(text):
    """Removes closed `<think>…</think>` pairs and, for an unclosed tag,
    everything from the tag to the end (a model that ran out of tokens
    while thinking never wrote an answer)."""
    if not text:
        return ""
    cleaned = _THINK_PAIR_RE.sub("", text)
    open_match = (_THINK_OPEN_RE.search(cleaned)
                  or _THINK_BARE_RE.search(cleaned))
    if open_match:
        cleaned = cleaned[:open_match.start()]
    cleaned = _THINK_CLOSE_RE.sub("", cleaned)
    if cleaned != text:
        cleaned = re.sub(r"[ \t]{2,}", " ", cleaned)
        cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
    return cleaned


def strip_code_fences(text):
    """Unwraps markdown code fences and drops leftover fence lines."""
    if not text:
        return ""
    cleaned = _FENCE_BLOCK_RE.sub(lambda m: m.group(1), text)
    cleaned = _FENCE_INLINE_RE.sub(lambda m: m.group(1), cleaned)
    cleaned = _FENCE_LINE_RE.sub("", cleaned)
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
    return cleaned.strip("\n")


def strip_wrapping_quotes(text):
    """Removes quotes that wrap the whole answer, not quotes inside it.

    `"tag1", "tag2"` is left alone because the closing quote also occurs
    inside the text; `'…'`, `“…”`, `«…»` are handled too."""
    if not text:
        return ""
    cleaned = text.strip()
    while len(cleaned) >= 2:
        first, last = cleaned[0], cleaned[-1]
        if _QUOTE_PAIRS.get(first) != last:
            break
        inner = cleaned[1:-1]
        if last in inner and not (inner.startswith(last)
                                  and inner.endswith(last)):
            break
        cleaned = inner.strip()
    return cleaned


def clean_underscores(text):
    """Replaces `_` with a space (D45). Off for new user modes."""
    if not text:
        return ""
    cleaned = text.replace("_", " ")
    cleaned = re.sub(r"[ \t]{2,}", " ", cleaned)
    cleaned = "\n".join(line.rstrip() for line in cleaned.split("\n"))
    return cleaned


def clean_answer(answer, cleaning=None):
    """The full cleaning pipeline from D45, in the agreed order.

    `cleaning` follows `LLM_CLEANING_DEFAULTS`; missing keys take those
    defaults, so a mode file written before a later option existed
    still cleans sensibly. Thinking is always stripped (D44).
    """
    options = dict(LLM_CLEANING_DEFAULTS)
    if isinstance(cleaning, dict):
        options.update(cleaning)
    text = strip_think_blocks(answer or "")
    if options.get(LLM_CLEANING_STRIP_FENCES, True):
        text = strip_code_fences(text)
    if options.get(LLM_CLEANING_STRIP_QUOTES, True):
        text = strip_wrapping_quotes(text)
    if options.get(LLM_CLEANING_UNDERSCORES, False):
        text = clean_underscores(text)
    return text.strip()


# ------------------------------------------------------------------
# Sanity checks (warnings only)
# ------------------------------------------------------------------
def _split_tags(text):
    return [part.strip().lower()
            for part in re.split(r"[,\n]", text or "")
            if part.strip()]


def repeated_tag_stats(text):
    """`(ratio, tag, count, total)` for the most repeated tag.

    Case-insensitive and whitespace-trimmed; an empty text gives
    `(0.0, "", 0, 0)`."""
    tags = _split_tags(text)
    total = len(tags)
    if not total:
        return 0.0, "", 0, 0
    tag, count = Counter(tags).most_common(1)[0]
    return count / total, tag, count, total


def looks_cut_off(text):
    """Conservative D45 cut-off heuristic: only obvious damage counts.

    Unbalanced brackets, an odd number of double quotes, a trailing
    comma/colon/dash/ellipsis, or a dangling connector word. A tag list
    without a final period is normal and is not flagged."""
    cleaned = (text or "").strip()
    if not cleaned:
        return False

    stack = []
    for char in cleaned:
        if char in _BRACKET_PAIRS:
            stack.append(_BRACKET_PAIRS[char])
        elif char in _BRACKET_PAIRS.values():
            if not stack or stack.pop() != char:
                return True
    if stack:
        return True

    if cleaned.count('"') % 2 == 1:
        return True

    if cleaned.endswith((",", ";", ":", "-", "\u2014", "\u2026")):
        return True
    if cleaned.endswith("..."):
        return True

    last = re.split(r"[\s,]+", cleaned)[-1]
    last = last.strip(".,!?;:()[]{}\"'")
    return last.lower() in _DANGLING_WORDS


@dataclass(frozen=True)
class AnswerCheck:
    """Result of `validate_answer`. `empty` is the only error; the
    warnings are codes from `LLM_WARNING_TEXT`."""

    empty: bool
    warnings: tuple
    repeated_ratio: float = 0.0
    repeated_tag: str = ""


def validate_answer(text, *, ratio_threshold=LLM_REPEATED_TAG_RATIO,
                    min_tags=LLM_REPEATED_TAG_MIN_TAGS):
    """Empty answer -> `empty=True`. Repetition and cut-off are warnings."""
    if not (text or "").strip():
        return AnswerCheck(empty=True, warnings=())
    ratio, tag, _count, total = repeated_tag_stats(text)
    warnings = []
    if total >= min_tags and ratio >= ratio_threshold:
        warnings.append(LLM_WARN_REPEATED_TAGS)
    if looks_cut_off(text):
        warnings.append(LLM_WARN_CUT_OFF)
    return AnswerCheck(empty=False, warnings=tuple(warnings),
                       repeated_ratio=ratio, repeated_tag=tag)


# ------------------------------------------------------------------
# Marker engine (S78, D49/D50/D51)
# ------------------------------------------------------------------
def _marker_flag(value):
    """`verify` wins only on a real truthy value; a hand-edited string
    "false" must not turn the check on."""
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        return value.strip().lower() in ("1", "true", "yes", "on")
    return False


def normalize_markers(raw):
    """Tolerant reader for a mode's marker list (D49).

    One row per scope (the first usable one wins), known scopes only,
    both halves forced to strings. A row with two empty halves is off
    and is dropped; a row with one empty half stays and is applied as
    that half, like the assembly wrappers (D46).
    """
    rows = []
    if not isinstance(raw, (list, tuple)):
        return rows
    seen = set()
    for item in raw:
        if not isinstance(item, dict):
            continue
        scope = item.get(LLM_MARKER_SCOPE)
        scope = scope.strip().lower() if isinstance(scope, str) else ""
        if scope not in LLM_SCOPES or scope in seen:
            continue
        prefix = item.get(LLM_MARKER_PREFIX)
        suffix = item.get(LLM_MARKER_SUFFIX)
        prefix = prefix if isinstance(prefix, str) else ""
        suffix = suffix if isinstance(suffix, str) else ""
        if not prefix and not suffix:
            continue
        seen.add(scope)
        rows.append({
            LLM_MARKER_SCOPE: scope,
            LLM_MARKER_PREFIX: prefix,
            LLM_MARKER_SUFFIX: suffix,
            LLM_MARKER_VERIFY: _marker_flag(item.get(LLM_MARKER_VERIFY)),
        })
    return rows


def _scope_sequence(scopes):
    if isinstance(scopes, str):
        return (scopes,)
    if isinstance(scopes, (list, tuple)):
        return tuple(scopes)
    return ()


def _paragraph_entries(paragraphs):
    """Normalises `[(scope_or_scopes, text)]` into `(scopes, text)`,
    dropping empty text: an empty block is never marked (D49)."""
    entries = []
    for item in paragraphs or ():
        if not isinstance(item, (list, tuple)) or len(item) != 2:
            continue
        scopes, text = item
        if not isinstance(text, str) or not text.strip():
            continue
        entries.append((_scope_sequence(scopes), text))
    return entries


def _applied_markers(paragraphs, markers):
    """Pairs each paragraph with the one marker row that wraps it.

    A paragraph may belong to several scopes (a character line is
    `character_outfit`, `character` and `outfit` at once). Markers do
    not nest (D49 allows one row per scope), so the first configured
    scope in the paragraph's own order wins: for characters that is
    `character_outfit` before `character` before `outfit`, matching
    D47's nesting. Returns `[(row, text)]`; paragraphs without a
    configured marker are skipped.
    """
    rows = {row[LLM_MARKER_SCOPE]: row for row in normalize_markers(markers)}
    applied = []
    for scopes, text in _paragraph_entries(paragraphs):
        row = _marker_for(rows, scopes)
        if row is not None:
            applied.append((row, text))
    return applied


def _marker_for(rows, scopes):
    for scope in scopes:
        row = rows.get(scope)
        if row is not None:
            return row
    return None


def build_llm_view(paragraphs, markers=None, wrappers=None):
    """The text sent to the LLM: assembled paragraphs + marker pairs.

    `paragraphs` comes from
    `backend.prompt_builder.generate_standard_paragraphs`, i.e.
    `[(scopes, text)]` in assembly order with the assembly wrappers
    already applied (S77). Markers sit outside them (D49), one pair per
    paragraph, chosen by `_applied_markers`. Paragraphs are joined with
    a blank line, exactly like the Positive prompt.

    `wrappers` is accepted for the plan's D50 signature but is not
    applied here: the block builders already applied it in S77, so
    re-applying it would double-wrap the prompt. Pass `None` when only
    the view is needed; `wrapper_count_issues(view, answer, wrappers)`
    covers the D51 check on the answer.
    """
    rows = {row[LLM_MARKER_SCOPE]: row for row in normalize_markers(markers)}
    parts = []
    for scopes, text in _paragraph_entries(paragraphs):
        row = _marker_for(rows, scopes)
        if row is None:
            parts.append(text)
        else:
            parts.append(
                f"{row[LLM_MARKER_PREFIX]}{text}{row[LLM_MARKER_SUFFIX]}")
    return "\n\n".join(parts)


def _marker_strings(markers):
    """Every non-empty marker half, longest first, plus its scope.

    Longest first matters when one marker is a substring of another:
    removing `[LOCK]` before `[LOCK-SCENE]` would leave fragments of the
    longer one behind. Returns `[(string, scope)]`.
    """
    strings = []
    for row in normalize_markers(markers):
        for key in (LLM_MARKER_PREFIX, LLM_MARKER_SUFFIX):
            value = row[key]
            if value:
                strings.append((value, row[LLM_MARKER_SCOPE]))
    strings.sort(key=lambda item: len(item[0]), reverse=True)
    return strings


def strip_markers(answer, markers=None):
    """Removes every marker string from an answer, by exact match.

    Markers are text chosen by the user, so the only safe operation is
    replacing the exact strings (D51). Longer strings go first, so
    overlapping markers cannot leave a piece of the longer one. The
    result is tidied: trailing spaces per line, blank-line runs, and the
    ends. `marker_fragments` reports what is left to warn about.
    """
    text = (answer or "").replace("\r\n", "\n").replace("\r", "\n")
    for value, _scope in _marker_strings(markers):
        text = text.replace(value, "")
    lines = [line.rstrip() for line in text.split("\n")]
    text = "\n".join(lines)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def marker_fragments(text, markers=None):
    """Marker strings (or their inner words) still present after a strip.

    Exact leftovers are caught directly. A "partial leftover" — the
    model rewrote a marker, e.g. a space inside it — is caught through
    the marker's alphanumeric core when that core is at least three
    characters long (`[LOCK]` -> `LOCK`), because a rewritten marker
    normally keeps the word. A core is not repeated when a full marker
    string that contains it was already found. Purely punctuation
    markers such as `||` are only checked as exact strings: searching
    for them would flag ordinary text.
    """
    cleaned = text or ""
    full = []
    for value, _scope in _marker_strings(markers):
        if len(value) >= 2 and value in cleaned and value not in full:
            full.append(value)
    found = list(full)
    for value, _scope in _marker_strings(markers):
        core = re.sub(r"^[^0-9A-Za-z]+|[^0-9A-Za-z]+$", "", value)
        if len(core) < 3 or core not in cleaned or core in found:
            continue
        if any(core in marker for marker in full):
            continue
        found.append(core)
    return found


@dataclass(frozen=True)
class VerifyResult:
    """`verify_locked` outcome (D51). `missing` / `changed` are scopes.

    `checked` lists the scopes whose pair was found and compared; an
    empty `ok` is what opens the "Locked text changed / could not be
    verified" dialog after the answer.
    """

    ok: bool
    checked: tuple = ()
    missing: tuple = ()
    changed: tuple = ()


def _normalise_whitespace(text):
    """Whitespace-normalised content for the D51 comparison."""
    return " ".join((text or "").replace("\r\n", "\n").split())


def verify_locked(answer, original_blocks, markers=None):
    """Compares the text between every applied `verify` pair (D51).

    `original_blocks` is the same paragraph list given to
    `build_llm_view`. Only markers actually applied to a paragraph are
    checked, so a configured marker that never wrapped anything cannot
    produce a false "missing". A verify row needs both halves to be
    checkable; half-filled rows are ignored. The model may reflow lines
    inside the pair: the comparison ignores all whitespace.
    """
    applied = _applied_markers(original_blocks, markers)
    expected = {}
    for row, text in applied:
        expected.setdefault(row[LLM_MARKER_SCOPE], []).append(text)

    checked, missing, changed = [], [], []
    seen = set()
    for row, _text in applied:
        scope = row[LLM_MARKER_SCOPE]
        if scope in seen or not row[LLM_MARKER_VERIFY]:
            continue
        seen.add(scope)
        prefix = row[LLM_MARKER_PREFIX]
        suffix = row[LLM_MARKER_SUFFIX]
        if not prefix or not suffix:
            continue
        pattern = re.compile(
            re.escape(prefix) + r"(.*?)" + re.escape(suffix), re.DOTALL)
        found = pattern.findall(answer or "")
        if not found:
            missing.append(scope)
            continue
        checked.append(scope)
        want = _normalise_whitespace("\n\n".join(expected.get(scope, [])))
        got = _normalise_whitespace("\n\n".join(found))
        if want != got:
            changed.append(scope)
    return VerifyResult(ok=not missing and not changed,
                        checked=tuple(checked), missing=tuple(missing),
                        changed=tuple(changed))


@dataclass(frozen=True)
class WrapperCountIssue:
    """One assembly wrapper string that came back less often (D51)."""

    scope: str
    value: str
    expected: int
    actual: int


def wrapper_count_issues(view_text, answer_text, wrappers=None):
    """Wrapper halves that occur less often in the answer than in the
    view. An answer that merges or drops wrapped text is worth a status
    warning, never a block (D51). Empty halves are ignored."""
    view_text = view_text or ""
    answer_text = answer_text or ""
    issues = []
    for row in wrappers or ():
        if not isinstance(row, dict):
            continue
        scope = row.get("scope") or ""
        for key in ("prefix", "suffix"):
            value = row.get(key) or ""
            if not value:
                continue
            want = view_text.count(value)
            got = answer_text.count(value)
            if got < want:
                issues.append(WrapperCountIssue(scope, value, want, got))
    return issues

