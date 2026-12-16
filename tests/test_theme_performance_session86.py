"""Session 86 — theme performance (blur and Card/Background opacity).

Covers the S86.2 blur cache/downscale contract and S86.3 debounced slider
handlers:

  * radius-only changes reuse the decoded source QPixmap (no re-decode);
  * the same radius/fit/opacity refresh reuses the cached blurred result;
  * changing the source (path, or replacing the file at the same path)
    invalidates the cache;
  * the blurred 4K output keeps the source dimensions;
  * a 4K radius change stays under the 200 ms budget;
  * a burst of slider ticks produces one deferred apply_theme call;
  * a mouse release commits immediately and the debounce does not
    duplicate it;
  * the value labels update immediately, settings are persisted only on
    the commit;
  * switching tabs/themes during the debounce never applies a stale value.

Run:
    python -m pytest tests/test_theme_performance_session86.py -q
"""
import os
import shutil
import statistics
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PIL import Image, ImageDraw
from PyQt6.QtGui import QPixmap
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication

import main as main_module
import ui.widgets.background_surface as bgs
from backend.constants import THEMES
from backend.file_manager import load_json
from backend.theme_derive import hex_to_rgba


def _app():
    return QApplication.instance() or QApplication(sys.argv)


_SHARED = {}


def _make_png(path, size=(3840, 2160), color=(22, 30, 54)):
    img = Image.new("RGB", size, color)
    draw = ImageDraw.Draw(img)
    w, h = size
    draw.rectangle((w // 10, h // 10, w // 3, h // 2), fill=(200, 90, 70))
    draw.ellipse((w // 2, h // 8, w - w // 10, h - h // 5), fill=(60, 150, 190))
    draw.line((0, h, w, 0), fill=(230, 230, 230), width=max(1, w // 500))
    img.save(path, "PNG")


def setUpModule():
    _SHARED["app"] = _app()
    _SHARED["root"] = tempfile.mkdtemp(prefix="pf_s86_tests_")
    _SHARED["patch"] = patch.object(
        main_module, "_app_root_dir", lambda: _SHARED["root"])
    _SHARED["patch"].start()
    _SHARED["w"] = main_module.MainWindow()
    _SHARED["w"]._request_model_files = lambda: None
    _SHARED["w"]._model_files_loading = False

    media = os.path.join(_SHARED["root"], "media")
    os.makedirs(media, exist_ok=True)
    _SHARED["media"] = media
    _SHARED["bg4k"] = os.path.join(media, "bg4k.png")
    _SHARED["bg_small"] = os.path.join(media, "small.png")
    _make_png(_SHARED["bg4k"])
    _make_png(_SHARED["bg_small"], size=(160, 90), color=(80, 40, 120))

    # Tiny background stored in the window's data dir for the slider tests.
    theme_dir = os.path.join(_SHARED["w"].data_dir, "theme")
    os.makedirs(theme_dir, exist_ok=True)
    stored = os.path.join(theme_dir, "background.png")
    _make_png(stored, size=(64, 48))
    _SHARED["stored_bg"] = stored


def tearDownModule():
    w = _SHARED.get("w")
    if w is not None:
        for name in ("_card_alpha_debounce", "_bg_opacity_debounce",
                     "_bg_blur_debounce", "_custom_preview_timer"):
            timer = getattr(w, name, None)
            if timer is not None:
                timer.stop()
        w.close()
        w.deleteLater()
    if "patch" in _SHARED:
        _SHARED["patch"].stop()
    shutil.rmtree(_SHARED.get("root", ""), ignore_errors=True)


class BackgroundBlurCacheTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.qapp = _SHARED["app"]
        cls.big = _SHARED["bg4k"]
        cls.small = _SHARED["bg_small"]
        cls.media = _SHARED["media"]

    def setUp(self):
        self._orig_pixmap = bgs.QPixmap

    def tearDown(self):
        bgs.QPixmap = self._orig_pixmap

    def _counting_pixmap(self):
        real = self._orig_pixmap

        class CountingPixmap(real):
            decodes = 0

            def __init__(self, *args):
                if args and isinstance(args[0], str):
                    CountingPixmap.decodes += 1
                super().__init__(*args)

        bgs.QPixmap = CountingPixmap
        return CountingPixmap

    def test_radius_change_does_not_re_decode_the_source_file(self):
        Counting = self._counting_pixmap()
        surface = bgs.BackgroundSurface()
        self.addCleanup(surface.deleteLater)

        surface.set_background(self.big, blur_radius=0)
        self.assertEqual(Counting.decodes, 1)
        with patch.object(bgs, "_blur_pixmap", wraps=bgs._blur_pixmap) as spy:
            surface.set_background(self.big, blur_radius=10)
            self.assertEqual(spy.call_count, 1)
            surface.set_background(self.big, blur_radius=20)
            self.assertEqual(spy.call_count, 2)
        self.assertEqual(Counting.decodes, 1)

    def test_same_radius_twice_and_fit_opacity_refresh_reuse_the_cache(self):
        Counting = self._counting_pixmap()
        surface = bgs.BackgroundSurface()
        self.addCleanup(surface.deleteLater)

        surface.set_background(self.big, blur_radius=0)
        with patch.object(bgs, "_blur_pixmap", wraps=bgs._blur_pixmap) as spy:
            surface.set_background(self.big, blur_radius=15)
            self.assertEqual(spy.call_count, 1)
            first_pixmap = surface._pixmap
            # Same source + same radius: neither blur nor decode again.
            surface.set_background(self.big, blur_radius=15)
            self.assertEqual(spy.call_count, 1)
            self.assertIs(surface._pixmap, first_pixmap)
            # Fit mode and opacity are applied at paint time; still no
            # blur/decode.
            surface.set_background(self.big, fit_mode="fit_crop",
                                   opacity=40, blur_radius=15)
            self.assertEqual(spy.call_count, 1)
            self.assertIs(surface._pixmap, first_pixmap)
        self.assertEqual(Counting.decodes, 1)
        self.assertEqual(surface._fit_mode, "fit_crop")
        self.assertEqual(surface._opacity, 40)

    def test_source_change_invalidates_the_cache(self):
        Counting = self._counting_pixmap()
        surface = bgs.BackgroundSurface()
        self.addCleanup(surface.deleteLater)

        surface.set_background(self.big, blur_radius=10)
        self.assertEqual(Counting.decodes, 1)
        with patch.object(bgs, "_blur_pixmap", wraps=bgs._blur_pixmap) as spy:
            surface.set_background(self.small, blur_radius=10)
            self.assertEqual(spy.call_count, 1)
        self.assertEqual(Counting.decodes, 2)
        self.assertEqual(surface._source_pixmap.size(),
                         QPixmap(self.small).size())

    def test_replacing_the_file_at_the_same_path_invalidates_the_cache(self):
        Counting = self._counting_pixmap()
        changing = os.path.join(self.media, "changing.png")
        _make_png(changing, size=(24, 16), color=(10, 20, 30))
        surface = bgs.BackgroundSurface()
        self.addCleanup(surface.deleteLater)

        surface.set_background(changing, blur_radius=5)
        self.assertEqual(Counting.decodes, 1)
        # Replacing the upload keeps the same stored path; mtime/size must
        # invalidate the cached decode/blur.
        _make_png(changing, size=(32, 20), color=(200, 20, 30))
        surface.set_background(changing, blur_radius=5)
        self.assertEqual(Counting.decodes, 2)
        self.assertEqual(surface._source_pixmap.size(),
                         QPixmap(changing).size())

    def test_blurred_4k_output_matches_the_source_dimensions(self):
        surface = bgs.BackgroundSurface()
        self.addCleanup(surface.deleteLater)
        surface.set_background(self.big, blur_radius=12)
        self.assertEqual((surface._source_pixmap.width(),
                          surface._source_pixmap.height()), (3840, 2160))
        self.assertEqual((surface._pixmap.width(), surface._pixmap.height()),
                         (3840, 2160))

        source = self._orig_pixmap(self.big)
        out = bgs._blur_pixmap(source, 10)
        self.assertEqual((out.width(), out.height()), (3840, 2160))
        small_out = bgs._blur_pixmap(self._orig_pixmap(self.small), 10)
        self.assertEqual((small_out.width(), small_out.height()), (160, 90))

    def test_4k_radius_change_stays_within_the_200ms_budget(self):
        surface = bgs.BackgroundSurface()
        self.addCleanup(surface.deleteLater)
        surface.set_background(self.big, blur_radius=0)
        times = []
        for radius in (10, 20, 30):
            t0 = time.perf_counter()
            surface.set_background(self.big, blur_radius=radius)
            times.append(time.perf_counter() - t0)
        self.assertLess(statistics.median(times), 0.200,
                        f"4K radius-change times: {times}")


class SurfaceSliderDebounceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.w = _SHARED["w"]
        cls.stored_bg = _SHARED["stored_bg"]

    def setUp(self):
        w = self.w
        for name in ("_card_alpha_debounce", "_bg_opacity_debounce",
                     "_bg_blur_debounce", "_custom_preview_timer"):
            timer = getattr(w, name, None)
            if timer is not None:
                timer.stop()
        w._pending_card_alpha = None
        w._pending_bg_opacity = None
        w._pending_custom_preview = None
        w._window_qss_override_active = False
        if w.styleSheet():
            w.setStyleSheet("")
        settings = {
            "theme": "custom",
            "custom_theme_bg_image": self.stored_bg,
            "custom_theme_bg_fit": "stretch",
            "custom_theme_bg_opacity": 100,
            "custom_theme_card_alpha": 100,
            "custom_theme_bg_blur": 0,
            "custom_theme_base": "#1e1f26",
            "custom_theme_accent": "#7c8cff",
            "custom_theme_mode": "dark",
        }
        w.settings.update(settings)
        w.theme_name = "custom"
        w._refresh_custom_theme_controls_enabled()
        for slider, value, label, text in (
            (w.slider_custom_bg_opacity, 100,
             w.lbl_custom_bg_opacity_value, "100%"),
            (w.slider_custom_card_alpha, 100,
             w.lbl_custom_card_alpha_value, "100%"),
            (w.slider_custom_bg_blur, 0, w.lbl_custom_bg_blur_value, "0%"),
        ):
            slider.blockSignals(True)
            slider.setValue(value)
            slider.blockSignals(False)
            label.setText(text)

    def _fake_apply(self, calls):
        def fake_apply(app_obj, colors, *args, **kwargs):
            calls.append({
                "colors": dict(colors),
                "target": kwargs.get("target"),
            })
        return fake_apply

    def _wait_debounce(self):
        QTest.qWait(self.w._CUSTOM_SLIDER_DEBOUNCE_MS + 120)

    def test_timers_are_single_shot_and_within_the_planned_windows(self):
        w = self.w
        self.assertTrue(w._card_alpha_debounce.isSingleShot())
        self.assertTrue(w._bg_opacity_debounce.isSingleShot())
        self.assertGreaterEqual(w._card_alpha_debounce.interval(), 150)
        self.assertLessEqual(w._card_alpha_debounce.interval(), 200)
        self.assertGreaterEqual(w._bg_opacity_debounce.interval(), 150)
        self.assertLessEqual(w._bg_opacity_debounce.interval(), 200)
        self.assertTrue(w._bg_blur_debounce.isSingleShot())

    def test_card_alpha_burst_applies_once_and_persists_the_final_value(self):
        w = self.w
        calls = []
        with patch.object(main_module, "apply_theme", side_effect=self._fake_apply(calls)):
            for value in [98, 95, 92, 90, 88, 85, 83, 80, 78, 75, 72, 70]:
                w.slider_custom_card_alpha.setValue(value)
                self.assertEqual(w.lbl_custom_card_alpha_value.text(),
                                 f"{value}%")
            # Nothing applied or persisted while the burst/drag is live.
            self.assertEqual(calls, [])
            self.assertEqual(w.settings["custom_theme_card_alpha"], 100)
            self._wait_debounce()
            self.assertEqual(len(calls), 1)
            self.assertIs(calls[0]["target"], w)  # fast MainWindow-only apply
            self.assertEqual(
                calls[0]["colors"]["bg"],
                hex_to_rgba(w._active_colors()["bg"], 70))
            self.assertEqual(w.settings["custom_theme_card_alpha"], 70)
            persisted = load_json(w.settings_file, {})
            self.assertEqual(persisted.get("custom_theme_card_alpha"), 70)
            self.assertEqual(w.lbl_custom_card_alpha_value.text(), "70%")

    def test_card_alpha_release_applies_immediately_without_the_debounce(self):
        w = self.w
        calls = []
        with patch.object(main_module, "apply_theme", side_effect=self._fake_apply(calls)):
            for value in (95, 85, 75):
                w.slider_custom_card_alpha.setValue(value)
            self.assertEqual(calls, [])
            # A mouse release commits right away instead of waiting the
            # full debounce: this is what keeps release->settled under the
            # S86 acceptance budget.
            w.slider_custom_card_alpha.sliderReleased.emit()
            self.assertEqual(len(calls), 1)
            self.assertIs(calls[0]["target"], w)
            self.assertEqual(w.settings["custom_theme_card_alpha"], 75)
            # The debounce left running by the burst must not duplicate it.
            self.assertEqual(w._pending_card_alpha, None)
            self._wait_debounce()
            self.assertEqual(len(calls), 1)

    def test_bg_opacity_release_applies_immediately_without_the_debounce(self):
        w = self.w
        calls = []
        with patch.object(main_module, "apply_theme", side_effect=self._fake_apply(calls)):
            for value in (95, 85, 75):
                w.slider_custom_bg_opacity.setValue(value)
            self.assertEqual(calls, [])
            w.slider_custom_bg_opacity.sliderReleased.emit()
            self.assertEqual(len(calls), 1)
            self.assertEqual(w.settings["custom_theme_bg_opacity"], 75)
            self._wait_debounce()
            self.assertEqual(len(calls), 1)

    def test_bg_opacity_burst_applies_once_and_persists_the_final_value(self):
        w = self.w
        calls = []
        with patch.object(main_module, "apply_theme", side_effect=self._fake_apply(calls)):
            for value in [99, 96, 92, 90, 88, 85, 82, 80]:
                w.slider_custom_bg_opacity.setValue(value)
                self.assertEqual(w.lbl_custom_bg_opacity_value.text(),
                                 f"{value}%")
            self.assertEqual(calls, [])
            self.assertEqual(w.settings["custom_theme_bg_opacity"], 100)
            self._wait_debounce()
            self.assertEqual(len(calls), 1)
            self.assertIsNone(calls[0]["target"])
            self.assertEqual(w.settings["custom_theme_bg_opacity"], 80)
            persisted = load_json(w.settings_file, {})
            self.assertEqual(persisted.get("custom_theme_bg_opacity"), 80)
            self.assertEqual(w.central._opacity, 80)
            self.assertEqual(w.lbl_custom_bg_opacity_value.text(), "80%")

    def test_theme_switch_during_debounce_does_not_apply_a_stale_value(self):
        w = self.w
        calls = []
        with patch.object(main_module, "apply_theme", side_effect=self._fake_apply(calls)):
            for value in (90, 80, 60):
                w.slider_custom_card_alpha.setValue(value)
            self.assertEqual(calls, [])
            w._set_theme("dark")
            self.assertEqual(len(calls), 1)
            self.assertIsNone(calls[0]["target"])
            self.assertEqual(calls[0]["colors"]["bg"], THEMES["dark"]["bg"])
            self._wait_debounce()
            # The pending custom value is persisted but must not trigger a
            # second (stale) apply while Dark is active.
            self.assertEqual(len(calls), 1)
            self.assertEqual(calls[0]["colors"]["bg"], THEMES["dark"]["bg"])
            self.assertEqual(w.settings["custom_theme_card_alpha"], 60)
            self.assertEqual(w.theme_name, "dark")

    def test_tab_switch_during_debounce_applies_only_the_latest_value(self):
        w = self.w
        calls = []
        with patch.object(main_module, "apply_theme", side_effect=self._fake_apply(calls)):
            w.slider_custom_card_alpha.setValue(90)
            QTest.qWait(60)
            w.slider_custom_card_alpha.setValue(80)
            QTest.qWait(60)
            w.slider_custom_card_alpha.setValue(60)
            # Switch away from Settings before the debounce expires.
            w.stack.setCurrentWidget(w.tab_builder)
            self.assertEqual(calls, [])
            self._wait_debounce()
            self.assertEqual(len(calls), 1)
            self.assertIs(calls[0]["target"], w)
            self.assertEqual(
                calls[0]["colors"]["bg"],
                hex_to_rgba(w._active_colors()["bg"], 60))
            self.assertNotEqual(
                calls[0]["colors"]["bg"],
                hex_to_rgba(w._active_colors()["bg"], 90))
            self.assertEqual(w.settings["custom_theme_card_alpha"], 60)

    def test_blur_label_updates_immediately_and_commit_applies_once(self):
        w = self.w
        # Keep the tiny stored background so the commit is quick; blur=0
        # -> small radius on a 64x48 image.
        calls = []
        with patch.object(main_module, "apply_theme", side_effect=self._fake_apply(calls)):
            # Session 88: the slider reads 0-100 %; the persisted setting
            # is still the 0-30 px radius the blur is computed with.
            for value in (5, 10, 15, 20):
                w.slider_custom_bg_blur.setValue(value)
                self.assertEqual(w.lbl_custom_bg_blur_value.text(), f"{value}%")
            self.assertEqual(calls, [])
            QTest.qWait(w._BG_BLUR_DEBOUNCE_MS + 120)
            self.assertEqual(len(calls), 1)
            radius = w._blur_radius_from_percent(20)
            self.assertEqual(radius, 6)
            self.assertEqual(w.settings["custom_theme_bg_blur"], radius)
            persisted = load_json(w.settings_file, {})
            self.assertEqual(persisted.get("custom_theme_bg_blur"), radius)

    def test_blur_release_commits_immediately(self):
        w = self.w
        calls = []
        with patch.object(main_module, "apply_theme", side_effect=self._fake_apply(calls)):
            for value in (5, 10, 15):
                w.slider_custom_bg_blur.setValue(value)
            self.assertEqual(calls, [])
            w.slider_custom_bg_blur.sliderReleased.emit()
            self.assertEqual(len(calls), 1)
            radius = w._blur_radius_from_percent(15)
            self.assertEqual(radius, 5)
            self.assertEqual(w.settings["custom_theme_bg_blur"], radius)
            persisted = load_json(w.settings_file, {})
            self.assertEqual(persisted.get("custom_theme_bg_blur"), radius)
            # The debounce must not apply a second time.
            self._wait_debounce()
            self.assertEqual(len(calls), 1)

    def test_blur_release_without_a_change_does_not_reblur(self):
        w = self.w
        with patch.object(w, "_apply_theme_colors") as apply_mock, \
                patch.object(w, "_save_settings") as save_mock:
            w._bg_blur_debounce.stop()
            w.slider_custom_bg_blur.sliderReleased.emit()
            apply_mock.assert_not_called()
            save_mock.assert_not_called()


if __name__ == "__main__":
    unittest.main()
