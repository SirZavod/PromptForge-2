"""Session 40 — the paint surface behind everything else in the window.

`MainWindow`'s central widget is now one of these instead of a plain
`QWidget`. Why not just a QSS `background-image` rule on `#CentralBg`
the way every other themed surface in `ui/theme.py` works: QSS's
`background-image` only tiles or pins at a fixed corner, it has no
"stretch to fill" or "cover, cropping the overflow" mode, and both of
those are needed here (see additionalfeatures.md SESSION 40, "Fit
mode"). A real `paintEvent` override is the direct way to get
stretch/fit+crop/tile with an arbitrary window size, so that's what
this is.

Only paints the image (or, with none set, a flat fill). Every card,
sidebar, tab page etc. still gets its own opaque background from
`theme.py`'s QSS same as before — this widget only shows through the
outer margins/gaps around that content, which is exactly the "behind
the sidebar/page stack, not literally every card" scope the plan
called for (Session 40 follow-up widened those specific surfaces to
transparent so the image is actually visible there).

Session 40.1 — blur: there's no live "blur whatever's behind this
particular translucent card" compositor pass in QWidgets (that's a
QML/compositor thing, not a raster-paint thing) — trying to fake that
per-card, per-frame would mean re-grabbing and re-blurring a pixmap
under every card on every repaint/resize, which does not scale. Instead
this blurs the *source* background image itself, once, whenever the
image or blur radius changes (`_blur_pixmap` — a Pillow Gaussian blur,
cheap because it only depends on the image's own resolution, not the
window size or how many cards sit on top; Session 86 additionally
downscales large sources for the blur and scales the result back). The
existing stretch/fit_crop/tile drawing in `paintEvent` then just draws
that pre-blurred pixmap exactly like it drew the sharp one — same
per-frame cost as before, blur or not.
"""
import os

from PyQt6.QtCore import Qt, QRectF
from PyQt6.QtGui import QBrush, QColor, QImage, QPainter, QPixmap
from PyQt6.QtWidgets import QWidget

try:
    from PIL import Image, ImageFilter
    _PIL_AVAILABLE = True
except Exception:
    Image = None
    ImageFilter = None
    _PIL_AVAILABLE = False

FIT_MODES = ("stretch", "fit_crop", "tile")

# Session 86: Pillow's GaussianBlur cost grows with the source resolution,
# but the result is shown stretched/fit-cropped/tiled behind cards, never
# at 1:1 as a sharp photo. Blurring a copy whose longest side is at most
# this many pixels and scaling the result back to the source size looks
# effectively the same for a background image while cutting a 4K blur
# from ~300 ms to a few tens of milliseconds. Sources already at or below
# this size are blurred at full resolution, exactly as before.
BLUR_SOURCE_MAX_SIDE = 1280


def _blur_pixmap(pixmap: QPixmap, radius: int) -> QPixmap:
    """Gaussian-blurs `pixmap` via Pillow and returns a new QPixmap.
    Returns `pixmap` unchanged if Pillow isn't available or `radius` is
    0 — a missing optional dependency degrades to "no blur", not a
    crash.

    Session 86: large sources are downscaled (longest side
    `BLUR_SOURCE_MAX_SIDE`) before the blur and scaled back to the
    original size afterwards; the returned QPixmap always has the same
    dimensions as `pixmap`."""
    if not _PIL_AVAILABLE or radius <= 0:
        return pixmap
    qimg = pixmap.toImage().convertToFormat(QImage.Format.Format_RGBA8888)
    w, h = qimg.width(), qimg.height()
    if w <= 0 or h <= 0:
        return pixmap
    longest = max(w, h)
    if longest > BLUR_SOURCE_MAX_SIDE:
        scale = BLUR_SOURCE_MAX_SIDE / float(longest)
        work_w = max(1, int(round(w * scale)))
        work_h = max(1, int(round(h * scale)))
        work_img = qimg.scaled(
            work_w, work_h,
            Qt.AspectRatioMode.IgnoreAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        work_radius = max(0.1, radius * scale)
    else:
        work_w, work_h = w, h
        work_img = qimg
        work_radius = radius
    stride = work_img.bytesPerLine()
    ptr = work_img.constBits()
    ptr.setsize(work_img.sizeInBytes())
    buf = bytes(ptr)
    pil_img = Image.frombuffer("RGBA", (work_w, work_h), buf, "raw", "RGBA", stride, 1)
    blurred = pil_img.filter(ImageFilter.GaussianBlur(radius=work_radius))
    blurred_bytes = blurred.tobytes("raw", "RGBA")
    out_img = QImage(blurred_bytes, work_w, work_h, QImage.Format.Format_RGBA8888).copy()
    if (work_w, work_h) != (w, h):
        out_img = out_img.scaled(
            w, h,
            Qt.AspectRatioMode.IgnoreAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
    return QPixmap.fromImage(out_img)


def _file_stamp(path: str | None):
    """Cheap identity for a source file. Re-uploading a background with
    the same extension reuses the same stored path, so replacing the file
    must invalidate the cached decode/blur too; mtime+size does that
    without hashing a multi-megabyte image on every call."""
    if not path:
        return None
    try:
        st = os.stat(path)
        return (st.st_mtime_ns, st.st_size)
    except OSError:
        return None


class BackgroundSurface(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._source_pixmap: QPixmap | None = None  # always the sharp original
        self._pixmap: QPixmap | None = None  # what actually gets painted (blurred or not)
        self._fit_mode = "stretch"
        self._opacity = 100  # 0-100, brightness toward black — a convenience
        # slider, not automatic legibility protection (see the plan's
        # explicit "not our problem" call).
        self._blur_radius = 0
        self._bg_color = QColor("#1e1f26")
        self._loaded_path = None
        self._loaded_radius = None
        # Session 86 cache identity for the decoded source and the last
        # blurred result built from it.
        self._source_stamp = None
        self._blur_cache_key = None

    def set_bg_color(self, hex_color: str):
        """Flat fallback fill — used whenever no background image is
        set, and as the correct empty state (not a leftover image) once
        Custom is deselected."""
        self._bg_color = QColor(hex_color)
        self.update()

    def set_background(self, path: str | None, fit_mode: str = "stretch",
                        opacity: int = 100, blur_radius: int = 0):
        """`path=None` clears the image back to the flat fill. A path
        that fails to load (missing/corrupt file — the Session 40
        "moved/deleted on disk" case) also falls back to the flat fill
        rather than raising, so a stale settings entry can't crash
        startup."""
        self._fit_mode = fit_mode if fit_mode in FIT_MODES else "stretch"
        self._opacity = max(0, min(100, opacity))
        new_radius = max(0, blur_radius)
        if not path:
            self._source_pixmap = None
            self._pixmap = None
            self._blur_radius = new_radius
            self._loaded_path = None
            self._loaded_radius = None
            self._source_stamp = None
            self._blur_cache_key = None
            self.update()
            return
        stamp = _file_stamp(path)
        same_source = (
            path == self._loaded_path
            and self._source_pixmap is not None
            and stamp is not None
            and stamp == self._source_stamp
        )
        if same_source:
            # Session 86: reuse the decoded source. A radius-only change
            # (or a fit/opacity-only refresh) must never call QPixmap(path)
            # again.
            if new_radius == self._loaded_radius and self._pixmap is not None:
                # Same image, same blur — only fit-mode/opacity may have
                # changed, both of which are applied at paint time, not
                # here. Skip the blur entirely as well.
                self._blur_radius = new_radius
                self.update()
                return
            pm = self._source_pixmap
        else:
            pm = QPixmap(path)
            if pm.isNull():
                self._source_pixmap = None
                self._pixmap = None
                self._blur_radius = new_radius
                self._loaded_path = None
                self._loaded_radius = None
                self._source_stamp = None
                self._blur_cache_key = None
                self.update()
                return
            self._source_pixmap = pm
            self._loaded_path = path
            self._source_stamp = stamp
            self._blur_cache_key = None
        cache_key = (path, stamp, new_radius, pm.width(), pm.height())
        if cache_key == self._blur_cache_key and self._pixmap is not None:
            # Session 86: the last blurred result already belongs to this
            # exact (source, radius, target size) — e.g. a theme refresh
            # that rebuilds colors while only fit/opacity changed.
            self._blur_radius = new_radius
            self._loaded_radius = new_radius
            self.update()
            return
        self._blur_radius = new_radius
        self._pixmap = _blur_pixmap(pm, new_radius)
        self._blur_cache_key = cache_key
        self._loaded_radius = new_radius
        self.update()

    def has_image(self) -> bool:
        return self._pixmap is not None

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.fillRect(self.rect(), self._bg_color)
        if self._pixmap is not None:
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
            if self._fit_mode == "stretch":
                painter.drawPixmap(self.rect(), self._pixmap, QRectF(self._pixmap.rect()).toRect())
            elif self._fit_mode == "tile":
                painter.drawTiledPixmap(self.rect(), self._pixmap)
            else:  # fit_crop — scale to cover, center-crop the overflow
                scaled = self._pixmap.scaled(
                    self.size(), Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                    Qt.TransformationMode.SmoothTransformation)
                x = (scaled.width() - self.width()) // 2
                y = (scaled.height() - self.height()) // 2
                painter.drawPixmap(0, 0, scaled, x, y, self.width(), self.height())
            if self._opacity < 100:
                dim = QColor(0, 0, 0, int((100 - self._opacity) / 100 * 255))
                painter.fillRect(self.rect(), QBrush(dim))
        painter.end()

