"""Small window-modal "Exporting…/Importing…" progress dialog (Session 90).

The user asked for a tiny window whose label cycles `Exporting` →
`Exporting.` → `Exporting..` → `Exporting...` so a long export/import reads
as "still working" instead of "frozen". The animation only actually moves
because the work runs on a worker thread (see
`workers/library_io_worker.py`); a timer on a blocked GUI thread would
freeze exactly like the window did before.

The dialog has no buttons and refuses to close while it is running, so a
half-written archive can never be produced by an impatient click or Esc.
`start()` begins the animation, `stop()` ends it and lets the dialog be
closed by the caller.
"""
from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtWidgets import QDialog, QLabel, QVBoxLayout


class BusyProgressDialog(QDialog):
    """Window-modal busy dialog with an animated dots label."""

    #: how often the dots advance, in ms (4 states: "", ".", "..", "...")
    INTERVAL_MS = 400

    def __init__(self, parent=None, title="Working", message="Working"):
        super().__init__(parent)
        self._base = message or ""
        self._phase = 0
        self._running = False

        self.setWindowTitle(title)
        # Window-modal: the rest of the app is blocked for the duration,
        # so nothing can touch the library while it is being written.
        self.setWindowModality(Qt.WindowModality.WindowModal)
        # A running task must not be closable by the window's X either.
        self.setWindowFlag(Qt.WindowType.WindowCloseButtonHint, False)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 22, 28, 22)
        layout.setSpacing(8)

        self.lbl_text = QLabel(self._base)
        self.lbl_text.setObjectName("CardHeading")
        self.lbl_text.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.lbl_text)

        self.lbl_hint = QLabel("")
        self.lbl_hint.setObjectName("dim")
        self.lbl_hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_hint.setWordWrap(True)
        layout.addWidget(self.lbl_hint)

        self.setMinimumWidth(260)

        self._timer = QTimer(self)
        self._timer.setInterval(self.INTERVAL_MS)
        self._timer.timeout.connect(self._tick)

        self._sync_text()

    # ------------------------------------------------------------- api --
    def set_hint(self, text):
        """A short line under the animated word ("Zipping your library…")."""
        self.lbl_hint.setText(text or "")

    def start(self):
        self._running = True
        self._phase = 0
        self._sync_text()
        self._timer.start()

    def stop(self):
        self._running = False
        self._timer.stop()

    @property
    def running(self):
        return self._running

    def current_text(self):
        return self.lbl_text.text()

    # ---------------------------------------------------------- internal --
    def _tick(self):
        self._phase = (self._phase + 1) % 4
        self._sync_text()

    def _sync_text(self):
        self.lbl_text.setText(self._base + "." * self._phase)

    # --------------------------------------------------- close guards --
    def reject(self):
        """Esc must not dismiss a running task."""
        if self._running:
            return
        super().reject()

    def closeEvent(self, event):
        if self._running:
            event.ignore()
            return
        super().closeEvent(event)
