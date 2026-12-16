"""Session 91 tests: the Guide "Performance (Windows)" section and the
one-time first-run performance tip.

Pins behaviour:
  * the `performance` section exists in every Guide language and is listed
    in GUIDE_SECTION_ORDER;
  * GuideDialog can open directly on a requested section;
  * `themed_message_box.choice` returns True for the accept button and
    False for the dismiss button;
  * `MainWindow.maybe_show_performance_tip` shows exactly once: a missing
    flag shows the dialog, writes the flag, and opens the Guide section on
    "Open the Guide"; an already-present flag does nothing; a failed save
    never blocks startup.

Run headless:
    QT_QPA_PLATFORM=offscreen python -m pytest tests/test_performance_tip_session91.py -q
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import tempfile
from types import SimpleNamespace

import pytest
from PyQt6.QtWidgets import QApplication, QDialog

import main as main_module
from backend.constants import PERFORMANCE_TIP_SHOWN_SETTING, THEMES
from backend.file_manager import FileManagerError
from backend.guide_content import (
    GUIDE_CONTENT,
    GUIDE_LANGUAGES,
    GUIDE_SECTION_ORDER,
    reflow_paragraphs,
)
from ui.dialogs import themed_message_box
from ui.dialogs.guide_dialog import GuideDialog


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication(sys.argv)


# ------------------------------------------------------------------
# Guide content
# ------------------------------------------------------------------
def test_performance_section_in_every_language():
    assert "performance" in GUIDE_SECTION_ORDER
    for code in GUIDE_LANGUAGES:
        assert "performance" in GUIDE_CONTENT[code], f"{code} missing performance"
        title, body = GUIDE_CONTENT[code]["performance"]
        assert title.strip() and body.strip()
        assert "prompt_forge_data" in body
        assert "Windows Security" in body or "Windows" in body


def test_performance_section_in_section_order():
    assert GUIDE_SECTION_ORDER.index("performance") == GUIDE_SECTION_ORDER.index("settings") + 1


# ------------------------------------------------------------------
# GuideDialog section selection
# ------------------------------------------------------------------
def test_guide_dialog_opens_on_requested_section(qapp):
    with tempfile.TemporaryDirectory() as d:
        dlg = GuideDialog({}, os.path.join(d, "_settings.json"), THEMES["dark"],
                          section_key="performance")
        try:
            expected = GUIDE_SECTION_ORDER.index("performance")
            assert dlg.section_list.currentRow() == expected
            # Session 92 (D83): the dialog renders the reflowed body (hard
            # source line breaks unwrapped); content is unchanged.
            assert dlg.guide_txt.toPlainText() == reflow_paragraphs(
                GUIDE_CONTENT["en"]["performance"][1])
        finally:
            dlg.deleteLater()


def test_guide_dialog_unknown_section_falls_back_to_first(qapp):
    with tempfile.TemporaryDirectory() as d:
        dlg = GuideDialog({}, os.path.join(d, "_settings.json"), THEMES["dark"],
                          section_key="does_not_exist")
        try:
            assert dlg.section_list.currentRow() == 0
        finally:
            dlg.deleteLater()


# ------------------------------------------------------------------
# themed_message_box.choice
# ------------------------------------------------------------------
def test_choice_accept_and_dismiss(qapp, monkeypatch):
    seen = {}

    class _FakeBox:
        def __init__(self, parent, colors, kind, title, text, buttons,
                     button_labels=None):
            seen["title"] = title
            seen["labels"] = button_labels

        def exec(self):
            return QDialog.DialogCode.Accepted if seen["accept"] else QDialog.DialogCode.Rejected

    monkeypatch.setattr(themed_message_box, "_ThemedMessageBox", _FakeBox)

    seen["accept"] = True
    assert themed_message_box.choice(None, "T", "X", "Open the Guide", "Got it") is True
    assert seen["labels"] == ("Open the Guide", "Got it")
    assert seen["title"] == "T"

    seen["accept"] = False
    assert themed_message_box.choice(None, "T", "X", "Open the Guide", "Got it") is False


# ------------------------------------------------------------------
# First-run tip
# ------------------------------------------------------------------
def _fake_window(settings, data_dir="C:/PF/prompt_forge_data"):
    calls = {"guide": []}

    def open_guide(section_key=None):
        calls["guide"].append(section_key)

    win = SimpleNamespace(
        settings=settings,
        settings_file="C:/PF/prompt_forge_data/_settings.json",
        data_dir=data_dir,
        open_guide=open_guide,
    )
    return win, calls


def test_tip_shown_once_and_writes_flag(monkeypatch):
    saves = []
    monkeypatch.setattr(main_module, "save_json",
                        lambda path, data: saves.append((path, dict(data))))
    dialogs = []
    monkeypatch.setattr(
        themed_message_box, "choice",
        lambda *a, **k: dialogs.append(a) or True)

    settings = {}
    win, calls = _fake_window(settings)
    main_module.MainWindow.maybe_show_performance_tip(win)

    assert len(dialogs) == 1
    assert settings[PERFORMANCE_TIP_SHOWN_SETTING] is True
    assert len(saves) == 1
    assert saves[0][1][PERFORMANCE_TIP_SHOWN_SETTING] is True
    assert calls["guide"] == ["performance"]

    # Second call: flag is present -> no dialog, no save, no guide.
    main_module.MainWindow.maybe_show_performance_tip(win)
    assert len(dialogs) == 1
    assert len(saves) == 1
    assert calls["guide"] == ["performance"]


def test_tip_text_and_labels(monkeypatch):
    seen = {}

    def fake_choice(parent, title, text, accept_label, reject_label):
        seen.update(title=title, text=text,
                    accept=accept_label, reject=reject_label)
        return False

    monkeypatch.setattr(themed_message_box, "choice", fake_choice)
    monkeypatch.setattr(main_module, "save_json", lambda *a, **k: None)

    settings = {}
    win, calls = _fake_window(settings, data_dir="D:/Apps/PromptForge/prompt_forge_data")
    main_module.MainWindow.maybe_show_performance_tip(win)

    assert "D:/Apps/PromptForge/prompt_forge_data" in seen["text"]
    assert "Guide" in seen["text"]
    assert seen["accept"] == "Open the Guide"
    assert seen["reject"] == "Got it"
    assert calls["guide"] == [], "\"Got it\" must not open the Guide"
    # Flag is written even when the user just dismisses the tip.
    assert settings[PERFORMANCE_TIP_SHOWN_SETTING] is True


def test_tip_does_nothing_when_already_shown(monkeypatch):
    def boom(*a, **k):
        raise AssertionError("must not be called when the flag is set")

    monkeypatch.setattr(main_module, "save_json", boom)
    monkeypatch.setattr(themed_message_box, "choice", boom)
    settings = {PERFORMANCE_TIP_SHOWN_SETTING: True}
    win, calls = _fake_window(settings)
    main_module.MainWindow.maybe_show_performance_tip(win)
    assert calls["guide"] == []
    assert settings[PERFORMANCE_TIP_SHOWN_SETTING] is True


def test_tip_survives_failed_save(monkeypatch):
    def fail_save(*a, **k):
        raise FileManagerError("disk read-only")

    monkeypatch.setattr(main_module, "save_json", fail_save)
    shown = []
    monkeypatch.setattr(themed_message_box, "choice",
                        lambda *a, **k: shown.append(True) or False)
    monkeypatch.setattr(themed_message_box, "critical",
                        lambda *a, **k: (_ for _ in ()).throw(
                            AssertionError("a failed optional save must not alert")))

    settings = {}
    win, calls = _fake_window(settings)
    main_module.MainWindow.maybe_show_performance_tip(win)
    assert shown == [True]
    assert settings[PERFORMANCE_TIP_SHOWN_SETTING] is True


def test_open_guide_passes_section_key(monkeypatch):
    captured = {}

    class _FakeGuide:
        def __init__(self, settings, settings_file, colors, parent=None,
                     section_key=None):
            captured["section_key"] = section_key

        def exec(self):
            return 0

    monkeypatch.setattr(main_module, "GuideDialog", _FakeGuide)
    win = SimpleNamespace(
        settings={}, settings_file="_settings.json",
        _active_colors=lambda: THEMES["dark"])
    main_module.MainWindow.open_guide(win, "performance")
    assert captured["section_key"] == "performance"

    main_module.MainWindow.open_guide(win)
    assert captured["section_key"] is None
