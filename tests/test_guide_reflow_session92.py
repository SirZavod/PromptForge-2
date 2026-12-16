"""Session 92 tests: Guide paragraph reflow (D83).

The Guide bodies in `backend/guide_content.py` are hard-wrapped source
strings. `reflow_paragraphs()` unwraps them at render time so the
GuideDialog's QPlainTextEdit can word-wrap paragraphs to the dialog's
actual width (the old ragged breaks in ru/zh/ja; English gets the same
treatment and keeps identical wording).

Pins behaviour:
  * paragraphs are rebuilt without mid-paragraph newlines, while blank
    lines and numbered list items (`1. `, `2. ` ...) stay as boundaries;
  * no non-whitespace character is lost or duplicated in any language,
    and en/ru keep exactly the same word sequence;
  * CJK fragments join without an inserted space, Latin/mixed joins with
    one; CJK punctuation never gets a space next to it;
  * the function is idempotent and does not mutate the source data;
  * GuideDialog renders the reflowed text for every language, on first
    open and after switching language, and keeps non-English line counts
    dramatically lower than the hard-wrapped source.

Run headless:
    QT_QPA_PLATFORM=offscreen python -m pytest tests/test_guide_reflow_session92.py -q
"""
import os
import re
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PyQt6.QtWidgets import QApplication

from backend.constants import THEMES
from backend.guide_content import (
    GUIDE_CONTENT,
    GUIDE_LANGUAGES,
    GUIDE_SECTION_ORDER,
    reflow_paragraphs,
)
from ui.dialogs.guide_dialog import GuideDialog

LANGS = ("en", "ru", "zh", "ja")
_NUMBERED = re.compile(r"(?m)^\d+[.)]\s")


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication(sys.argv)


def _line_count(lang):
    return sum(
        len(GUIDE_CONTENT[lang][key][1].split("\n"))
        for key in GUIDE_SECTION_ORDER
    )


# ------------------------------------------------------------------
# Pure string rules
# ------------------------------------------------------------------
def test_join_rules_latin_cjk_and_punctuation():
    assert reflow_paragraphs("Hello\nworld") == "Hello world"
    assert reflow_paragraphs("Привет\nмир") == "Привет мир"
    assert reflow_paragraphs("你好\n世界") == "你好世界"
    assert reflow_paragraphs("こんにちは\n世界") == "こんにちは世界"
    # Latin <-> CJK letter: one space keeps the scripts readable.
    assert reflow_paragraphs("Library\n列表") == "Library 列表"
    assert reflow_paragraphs("列表\nBuilder") == "列表 Builder"
    # CJK punctuation never gets an inserted space next to it.
    assert reflow_paragraphs("Move to...、\nrename") == "Move to...、rename"
    assert reflow_paragraphs("data\n（folder）") == "data（folder）"
    assert reflow_paragraphs("です。\nLibrary") == "です。Library"


def test_blank_lines_and_numbered_items_are_boundaries():
    src = (
        "Intro line\ncontinued.\n"
        "\n"
        "1. First item\n"
        "   wrapped tail.\n"
        "2. Second item\n"
        "   also wrapped.\n"
        "3. Third.\n"
    )
    expected = (
        "Intro line continued.\n"
        "\n"
        "1. First item wrapped tail.\n"
        "2. Second item also wrapped.\n"
        "3. Third.\n"
    )
    assert reflow_paragraphs(src) == expected
    assert reflow_paragraphs(expected) == expected


def test_crlf_and_trailing_newline_preserved():
    assert reflow_paragraphs("a\r\nb\r\n\r\nc\r\n") == "a b\n\nc\n"
    assert reflow_paragraphs("single line") == "single line"
    assert reflow_paragraphs("") == ""


# ------------------------------------------------------------------
# Whole Guide data: structure preserved, no text lost
# ------------------------------------------------------------------
@pytest.mark.parametrize("lang", LANGS)
def test_reflow_preserves_every_section_structure(lang):
    for key in GUIDE_SECTION_ORDER:
        original = GUIDE_CONTENT[lang][key][1]
        reflowed = reflow_paragraphs(original)

        assert reflow_paragraphs(reflowed) == reflowed, (lang, key, "not idempotent")
        assert re.sub(r"\s+", "", original) == re.sub(r"\s+", "", reflowed), (
            lang, key, "non-whitespace text changed")
        assert original.count("\n\n") == reflowed.count("\n\n"), (
            lang, key, "paragraph separators changed")
        assert len(_NUMBERED.findall(original)) == len(_NUMBERED.findall(reflowed)), (
            lang, key, "numbered item count changed")
        # No continuation indentation or mid-paragraph hard breaks survive.
        for line in reflowed.split("\n"):
            if line.strip():
                assert line == line.strip(), (lang, key, "leading/trailing space")
        # Non-English text must actually shrink; English is idempotently
        # identical in wording (checked below), and every multi-line block
        # collapses to one line per paragraph/item.
        assert len(reflowed.split("\n")) <= len(original.split("\n")), (lang, key)


@pytest.mark.parametrize("lang", ("en", "ru"))
def test_latin_languages_keep_exact_word_sequence(lang):
    for key in GUIDE_SECTION_ORDER:
        original = GUIDE_CONTENT[lang][key][1]
        reflowed = reflow_paragraphs(original)
        assert original.split() == reflowed.split(), (lang, key)


@pytest.mark.parametrize("lang", ("ru", "zh", "ja"))
def test_non_english_bodies_are_mostly_single_line_paragraphs(lang):
    original_lines = _line_count(lang)
    reflowed_lines = sum(
        len(reflow_paragraphs(GUIDE_CONTENT[lang][key][1]).split("\n"))
        for key in GUIDE_SECTION_ORDER
    )
    assert reflowed_lines < original_lines / 2, (
        lang, original_lines, reflowed_lines)


def test_reflow_does_not_mutate_guide_data():
    before = {lang: {key: GUIDE_CONTENT[lang][key][1] for key in GUIDE_SECTION_ORDER}
              for lang in LANGS}
    for lang in LANGS:
        for key in GUIDE_SECTION_ORDER:
            reflow_paragraphs(GUIDE_CONTENT[lang][key][1])
    for lang in LANGS:
        for key in GUIDE_SECTION_ORDER:
            assert GUIDE_CONTENT[lang][key][1] == before[lang][key]


# ------------------------------------------------------------------
# GuideDialog renders the reflowed text
# ------------------------------------------------------------------
@pytest.mark.parametrize("lang", LANGS)
def test_dialog_renders_reflowed_body(qapp, lang):
    with tempfile.TemporaryDirectory() as d:
        dlg = GuideDialog(
            {"guide_language": lang},
            os.path.join(d, "_settings.json"),
            THEMES["dark"],
            section_key="library",
        )
        try:
            raw = GUIDE_CONTENT[lang]["library"][1]
            expected = reflow_paragraphs(raw)
            assert dlg.guide_txt.toPlainText() == expected
            assert expected != raw

            # Selecting another section also goes through reflow.
            perf_index = GUIDE_SECTION_ORDER.index("performance")
            dlg.section_list.setCurrentRow(perf_index)
            assert dlg.guide_txt.toPlainText() == reflow_paragraphs(
                GUIDE_CONTENT[lang]["performance"][1])
        finally:
            dlg.deleteLater()


def test_dialog_renders_reflowed_body_after_language_switch(qapp):
    with tempfile.TemporaryDirectory() as d:
        dlg = GuideDialog(
            {"guide_language": "en"},
            os.path.join(d, "_settings.json"),
            THEMES["dark"],
            section_key="library",
        )
        try:
            dlg.lang_combo.setCurrentText(GUIDE_LANGUAGES["ru"])
            assert dlg.guide_txt.toPlainText() == reflow_paragraphs(
                GUIDE_CONTENT["ru"]["library"][1])
            dlg.lang_combo.setCurrentText(GUIDE_LANGUAGES["ja"])
            assert dlg.guide_txt.toPlainText() == reflow_paragraphs(
                GUIDE_CONTENT["ja"]["library"][1])
        finally:
            dlg.deleteLater()
