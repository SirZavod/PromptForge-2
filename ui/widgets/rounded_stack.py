"""Session 88: the page underlay — a QStackedWidget whose painted area
has rounded corners.

Every tab is painted on one big inset rectangle (the stack plus the
scroll viewports/plain containers inside each page). In the Custom theme
the background image shows around that rectangle, so its square corners
read as an inconsistency next to the rounded cards.

QSS `border-radius` cannot fix this on its own: the visible rectangle is
painted by several descendants, not just the stack, so rounding the
stack's own background still leaves every child's square corner on top.
A mask clips the whole subtree in one go, keeps the existing single-layer
background blending (no stacked alpha) and changes no layout.
"""
from PyQt6.QtCore import QRectF
from PyQt6.QtGui import QPainterPath, QRegion
from PyQt6.QtWidgets import QStackedWidget


class RoundedStack(QStackedWidget):
    """`QStackedWidget` clipped to a rounded rectangle of `RADIUS` px."""

    # Same radius as the other large panels (HistoryList / GalleryCell);
    # the smaller #Card surfaces use 8.
    RADIUS = 10

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._apply_rounded_mask()

    def showEvent(self, event):
        super().showEvent(event)
        self._apply_rounded_mask()

    def _apply_rounded_mask(self):
        width, height = self.width(), self.height()
        radius = self.RADIUS
        if width < 2 * radius or height < 2 * radius:
            self.clearMask()
            return
        path = QPainterPath()
        path.addRoundedRect(QRectF(0, 0, width, height), radius, radius)
        self.setMask(QRegion(path.toFillPolygon().toPolygon()))