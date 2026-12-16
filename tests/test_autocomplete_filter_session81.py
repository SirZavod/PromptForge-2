"""Session 81 follow-up: the autocomplete app-wide filter is popup-only.

Why this exists: every `AutocompleteCombobox` used to install itself as
a `QApplication` event filter for its whole lifetime. The filter is only
useful while a popup is open — it catches a press on empty space that
never gives the line edit a FocusOut (Session 25) — but keeping it
installed meant one Python callback per event per combo for the life of
the process. A Builder tab has about a dozen combos, so the app paid
10-20 callbacks on every event, and the test suite (which builds
hundreds of tabs) slowed down more and more until a single test took
seconds. Installed in `_open_popup`, removed in `_close_popup`.

Run headless with:
    QT_QPA_PLATFORM=offscreen python -m pytest tests/test_autocomplete_filter_session81.py -q
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import unittest

from PyQt6.QtCore import QEvent, QPointF, Qt
from PyQt6.QtGui import QMouseEvent
from PyQt6.QtWidgets import QApplication, QWidget

from ui.widgets.autocomplete import AutocompleteCombobox


class FilterCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication(sys.argv)

    def make_combo(self, items=("Alpha", "Beta", "Gamma")):
        combo = AutocompleteCombobox()
        combo.set_items(list(items))
        self.addCleanup(combo._close_popup)
        self.addCleanup(combo.deleteLater)
        return combo

    def press(self, widget):
        pos = QPointF(1.0, 1.0)
        event = QMouseEvent(
            QEvent.Type.MouseButtonPress, pos, pos,
            Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier)
        QApplication.sendEvent(widget, event)


class TestFilterLifecycle(FilterCase):
    def test_no_filter_before_the_popup_opens(self):
        combo = self.make_combo()
        self.assertFalse(combo._app_filter_installed)

    def test_open_installs_and_close_removes_it(self):
        combo = self.make_combo()
        combo._open_popup(["Alpha"])
        self.assertTrue(combo._app_filter_installed)
        self.assertIsNotNone(combo._popup)
        combo._close_popup()
        self.assertFalse(combo._app_filter_installed)
        self.assertIsNone(combo._popup)

    def test_typing_opens_once_and_reuses_the_same_filter(self):
        combo = self.make_combo()
        combo._on_text_edited("a")
        self.assertTrue(combo._app_filter_installed)
        combo._on_text_edited("al")
        self.assertTrue(combo._app_filter_installed)
        self.assertEqual(len(combo._popup_values), 1)
        combo._close_popup()
        self.assertFalse(combo._app_filter_installed)

    def test_filter_goes_away_when_the_text_stops_matching(self):
        combo = self.make_combo()
        combo._on_text_edited("a")
        self.assertTrue(combo._app_filter_installed)
        combo._on_text_edited("zzz")
        self.assertIsNone(combo._popup)
        self.assertFalse(combo._app_filter_installed)

    def test_opening_another_combo_closes_the_first_and_moves_the_filter(self):
        first = self.make_combo()
        second = self.make_combo(("One", "Two"))
        first._open_popup(["Alpha"])
        second._open_popup(["One"])
        self.assertFalse(first._app_filter_installed)
        self.assertIsNone(first._popup)
        self.assertTrue(second._app_filter_installed)


class TestOutsidePressStillWorks(FilterCase):
    def test_press_on_empty_space_closes_the_open_popup(self):
        combo = self.make_combo()
        combo._open_popup(["Alpha", "Beta"])
        other = QWidget()
        self.addCleanup(other.deleteLater)
        self.press(other)
        self.assertIsNone(combo._popup)
        self.assertFalse(combo._app_filter_installed)

    def test_a_press_with_no_popup_open_is_harmless(self):
        combo = self.make_combo()
        other = QWidget()
        self.addCleanup(other.deleteLater)
        self.press(other)
        self.assertIsNone(combo._popup)
        self.assertFalse(combo._app_filter_installed)

    def test_a_press_inside_the_popup_keeps_it_open(self):
        combo = self.make_combo()
        combo._open_popup(["Alpha", "Beta"])
        self.press(combo._listbox)
        self.assertIsNotNone(combo._popup)


class TestFilterDoesNotLeakAcrossWidgets(FilterCase):
    def test_many_combos_leave_no_filters_behind_when_closed(self):
        combos = [self.make_combo() for _ in range(20)]
        self.assertEqual(
            sum(1 for combo in combos if combo._app_filter_installed), 0)
        for combo in combos:
            combo._open_popup(["Alpha"])
            combo._close_popup()
        self.assertEqual(
            sum(1 for combo in combos if combo._app_filter_installed), 0)


if __name__ == "__main__":
    unittest.main()
