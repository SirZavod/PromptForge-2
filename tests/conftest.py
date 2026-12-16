"""Shared test setup: drop leftover top-level windows between modules.

Why this exists
---------------
The legacy Qt tests mostly build a `MainWindow` / `BuilderTab` /
`LibraryTab` in `setUp` and never delete it. In a single pytest process
those windows pile up: by the last third of the suite a few thousand
widgets are alive. Two things then get slow enough to look like a hang:

- every new window pays for the growing tree (`QWidget` construction and
  event dispatch walk the parent/child structure);
- `QApplication.setStyleSheet()` re-polishes *every* live widget, so a
  theme change late in the run takes minutes instead of milliseconds
  (`test_ui_widgets_session2.py::test_apply_theme_sets_app_stylesheet`
  applies a second theme on purpose).

The right long-term fix is per-test cleanup, but some suites reuse one
window across several tests (`MainWindowWiringTests` and friends), so a
global after-every-test sweep breaks 12 tests. Cleaning up at the end of
each *module* keeps the reuse intact and still caps the growth: a module
starts from a nearly empty process.

Only top-level windows with no parent are deleted, and `deleteLater` is
used instead of `close()` so no `closeEvent` (save prompts, worker
shutdown) runs as a side effect during collection teardown.
"""
import pytest


def _sweep_top_level_windows():
    try:
        from PyQt6.QtCore import QEvent
        from PyQt6.QtWidgets import QApplication
    except Exception:  # pragma: no cover - PyQt always present here
        return
    app = QApplication.instance()
    if app is None:
        return
    for widget in app.topLevelWidgets():
        if widget.isWindow() and widget.parent() is None:
            widget.deleteLater()
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    app.processEvents()


@pytest.fixture(scope="module", autouse=True)
def _cleanup_windows_after_module():
    yield
    _sweep_top_level_windows()
