"""Session 88: regression tests for the fixes selected from the Session 87
visual audit (`UI_Audit_S87.md`).

Only behaviour that can be pinned without pixels is tested here —
stylesheet scoping, enabled state, widget text, layout widths, dialog
labels. The visual before/after shots live in `inwork/_shots/s88/`.

Run:
    python -m pytest tests/test_ui_audit_session88_fixes.py -q
"""
import os
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtCore import QPoint
from PyQt6.QtGui import QColor, QImage
from PyQt6.QtWidgets import QApplication, QLabel, QPushButton

import main as main_module
from backend.constants import MAX_BACKGROUND_BLUR, THEMES
from ui.dialogs.library_export_import_dialog import LibraryExportImportDialog
from ui.tabs.history_tab import HistoryTab
from ui.tabs.library_tab import LibraryTab
from ui.widgets.rounded_stack import RoundedStack

_SHARED = {}


def setUpModule():
    _SHARED["app"] = QApplication.instance() or QApplication(sys.argv)
    _SHARED["root"] = tempfile.mkdtemp(prefix="pf_s88_")
    _SHARED["patch"] = patch.object(
        main_module, "_app_root_dir", lambda: _SHARED["root"])
    _SHARED["patch"].start()
    _SHARED["w"] = main_module.MainWindow()
    # Never start a real network thread from these tests.
    _SHARED["w"]._request_model_files = lambda: None
    _SHARED["w"]._model_files_loading = False


def tearDownModule():
    w = _SHARED.get("w")
    if w is not None:
        w.close()
        w.deleteLater()
    if "patch" in _SHARED:
        _SHARED["patch"].stop()
    shutil.rmtree(_SHARED.get("root", ""), ignore_errors=True)


def _write_background(dir_path: str) -> str:
    theme_dir = os.path.join(dir_path, "theme")
    os.makedirs(theme_dir, exist_ok=True)
    path = os.path.join(theme_dir, "background.png")
    img = QImage(8, 8, QImage.Format.Format_RGB32)
    img.fill(QColor(32, 48, 64))
    img.save(path, "PNG")
    return path


# ---------------------------------------------------------------------------
# F1 (P0): the Custom-theme background must not make every card transparent
# ---------------------------------------------------------------------------
class TestCustomBackgroundSurfaces(unittest.TestCase):
    def setUp(self):
        self.w = _SHARED["w"]
        self.w._set_theme("dark")

    def tearDown(self):
        self.w._set_theme("dark")

    def test_transparent_page_rule_is_scoped_to_the_containers(self):
        """A selector-less `background: transparent;` set on a parent is
        inherited by its children, which wiped the `#Card` fill off every
        card. The rule must name its own widget."""
        w = self.w
        bg = _write_background(w.data_dir)
        w.settings["custom_theme_bg_image"] = bg
        w.settings["custom_theme_bg_fit"] = "stretch"
        w.settings["custom_theme_bg_opacity"] = 100
        w.settings["custom_theme_card_alpha"] = 100
        w.settings["custom_theme_bg_blur"] = 0
        w._set_theme("custom")

        self.assertIn("#ContentSurface", w.content_surface.styleSheet())
        self.assertIn("#PageColumn", w.page_col.styleSheet())
        # The old broken form was exactly the bare declaration.
        self.assertNotEqual(
            w.content_surface.styleSheet().strip(), "background: transparent;")
        self.assertNotEqual(
            w.page_col.styleSheet().strip(), "background: transparent;")

    def test_switching_away_clears_the_transparent_rule(self):
        w = self.w
        bg = _write_background(w.data_dir)
        w.settings["custom_theme_bg_image"] = bg
        w._set_theme("custom")
        self.assertTrue(w.content_surface.styleSheet())
        w._set_theme("dark")
        self.assertEqual(w.content_surface.styleSheet(), "")
        self.assertEqual(w.page_col.styleSheet(), "")


# ---------------------------------------------------------------------------
# F3 / F7: History's delete button — state and label
# ---------------------------------------------------------------------------
class TestHistoryDeleteButton(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp_path = self._tmp.name
        self.tab = HistoryTab(self.tmp_path)

    def tearDown(self):
        self.tab.deleteLater()
        self._tmp.cleanup()

    def test_is_labelled_not_a_bare_glyph(self):
        self.assertEqual(self.tab.btn_delete.text(), "Delete")

    def test_disabled_when_nothing_is_selected(self):
        self.assertFalse(self.tab.btn_delete.isEnabled())

    def test_enabled_for_a_selected_entry_without_an_image(self):
        """Delete acts on the entry, so an entry whose image file is gone
        (or that never had one) must still be deletable."""
        self.tab.add_to_history("text only")
        self.tab.btn_filter_all.click()
        self.tab.list_history.setCurrentRow(0)
        self.assertTrue(self.tab.btn_delete.isEnabled())

    def test_disabled_again_after_selection_is_cleared(self):
        self.tab.add_to_history("text only")
        self.tab.btn_filter_all.click()
        self.tab.list_history.setCurrentRow(0)
        self.assertTrue(self.tab.btn_delete.isEnabled())
        self.tab.list_history.setCurrentRow(-1)
        self.assertFalse(self.tab.btn_delete.isEnabled())


# ---------------------------------------------------------------------------
# F4: Builder Steps / CFG fields must fit their placeholder
# ---------------------------------------------------------------------------
class TestSamplingFieldWidth(unittest.TestCase):
    def test_placeholder_fits_the_field(self):
        b = _SHARED["w"].tab_builder
        for field in (b.ent_comfy_steps, b.ent_comfy_cfg):
            self.assertEqual(field.placeholderText(), "From workflow")
            needed = field.fontMetrics().horizontalAdvance(
                field.placeholderText())
            # Fixed width, wide enough for the placeholder + QSS padding.
            self.assertEqual(field.minimumWidth(), field.maximumWidth())
            self.assertGreaterEqual(field.width(), needed + 16)

    def test_old_ninety_pixel_width_is_gone(self):
        b = _SHARED["w"].tab_builder
        self.assertGreater(b.ent_comfy_steps.maximumWidth(), 90)
        self.assertGreater(b.ent_comfy_cfg.maximumWidth(), 90)


# ---------------------------------------------------------------------------
# F5: one clear affordance for Library search and the model filter
# ---------------------------------------------------------------------------
class TestLibrarySearchClear(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.settings_file = os.path.join(self._tmp.name, "_settings.json")
        self.tab = LibraryTab(
            self._tmp.name, THEMES["dark"], {}, self.settings_file)

    def tearDown(self):
        self.tab.deleteLater()
        self._tmp.cleanup()

    def test_uses_the_built_in_clear_button(self):
        self.assertTrue(self.tab.ent_search.isClearButtonEnabled())

    def test_no_separate_glyph_button_is_left_over(self):
        glyphs = [b for b in self.tab.findChildren(QPushButton)
                  if b.text() == "✕"]
        self.assertEqual(glyphs, [])


# ---------------------------------------------------------------------------
# F6: the export/import report dialog uses the shared themed chrome
# ---------------------------------------------------------------------------
class TestExportReportDialog(unittest.TestCase):
    def setUp(self):
        self.dlg = LibraryExportImportDialog(
            "Library import report", "Added 3 entries", parent=None)

    def tearDown(self):
        self.dlg.deleteLater()

    def test_heading_uses_the_shared_card_heading(self):
        heading = self.dlg.findChild(QLabel, "CardHeading")
        self.assertIsNotNone(heading)
        self.assertEqual(heading.text(), "Library import report")

    def test_close_is_a_real_default_button_not_a_ghost(self):
        buttons = [b for b in self.dlg.findChildren(QPushButton)
                   if b.text() == "Close"]
        self.assertEqual(len(buttons), 1)
        self.assertNotEqual(buttons[0].objectName(), "ghost")
        self.assertTrue(buttons[0].isDefault())

    def test_resizable_for_long_reports(self):
        self.assertTrue(self.dlg.isSizeGripEnabled())


# ---------------------------------------------------------------------------
# F8: the Appearance card labels line up (no hand-padded spaces)
# ---------------------------------------------------------------------------
class TestAppearanceLabels(unittest.TestCase):
    def test_labels_have_no_leading_padding(self):
        w = _SHARED["w"]
        for label in (w.lbl_custom_base, w.lbl_custom_accent,
                      w.lbl_custom_background):
            self.assertEqual(label.text(), label.text().strip())
        self.assertEqual(w.lbl_custom_base.text(), "Base:")
        self.assertEqual(w.lbl_custom_accent.text(), "Accent:")
        self.assertEqual(w.lbl_custom_background.text(), "Background:")


# ---------------------------------------------------------------------------
# Follow-up: every Appearance slider reads as a percentage
# ---------------------------------------------------------------------------
class TestAppearanceSliderUnits(unittest.TestCase):
    def test_all_three_values_carry_a_percent_sign(self):
        w = _SHARED["w"]
        for slider, label in (
                (w.slider_custom_bg_opacity, w.lbl_custom_bg_opacity_value),
                (w.slider_custom_card_alpha, w.lbl_custom_card_alpha_value),
                (w.slider_custom_bg_blur, w.lbl_custom_bg_blur_value)):
            self.assertEqual(label.text(), f"{slider.value()}%")

    def test_blur_slider_is_a_percentage_and_the_setting_stays_a_radius(self):
        w = _SHARED["w"]
        self.assertEqual(w.slider_custom_bg_blur.minimum(), 0)
        self.assertEqual(w.slider_custom_bg_blur.maximum(), 100)
        self.assertEqual(w._blur_radius_from_percent(0), 0)
        self.assertEqual(w._blur_radius_from_percent(100), MAX_BACKGROUND_BLUR)
        self.assertEqual(
            w._blur_radius_from_percent(50), MAX_BACKGROUND_BLUR // 2)
        for percent in range(0, 101):
            radius = w._blur_radius_from_percent(percent)
            self.assertGreaterEqual(radius, 0)
            self.assertLessEqual(radius, MAX_BACKGROUND_BLUR)
        for radius in range(0, MAX_BACKGROUND_BLUR + 1):
            percent = w._blur_percent_from_radius(radius)
            self.assertGreaterEqual(percent, 0)
            self.assertLessEqual(percent, 100)

    def test_a_stored_radius_loads_as_the_matching_percentage(self):
        w = _SHARED["w"]
        self.assertEqual(
            w._blur_percent_from_radius(MAX_BACKGROUND_BLUR), 100)
        self.assertEqual(w._blur_percent_from_radius(0), 0)


# ---------------------------------------------------------------------------
# Follow-up: the page underlay is clipped to a rounded rectangle
# ---------------------------------------------------------------------------
class TestRoundedPageUnderlay(unittest.TestCase):
    def test_main_window_uses_the_rounded_stack(self):
        self.assertIsInstance(_SHARED["w"].stack, RoundedStack)

    def test_mask_follows_the_stack_size(self):
        stack = RoundedStack()
        stack.resize(400, 300)
        stack.show()
        _SHARED["app"].processEvents()
        region = stack.mask()
        self.assertFalse(region.isEmpty())
        # The very corners are cut away, the center is kept.
        self.assertFalse(region.contains(QPoint(0, 0)))
        self.assertFalse(region.contains(QPoint(399, 299)))
        self.assertTrue(region.contains(QPoint(200, 150)))
        stack.close()
        stack.deleteLater()

    def test_falls_back_to_no_mask_when_too_small(self):
        stack = RoundedStack()
        stack.resize(8, 8)
        stack.show()
        _SHARED["app"].processEvents()
        self.assertTrue(stack.mask().isEmpty())
        stack.close()
        stack.deleteLater()


if __name__ == "__main__":
    unittest.main()