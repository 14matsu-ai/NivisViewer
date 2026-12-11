"""Coalesced display-only color projection of already-rendered viewer images."""

from dataclasses import dataclass
from math import sqrt
from threading import Event

from PIL import Image, ImageEnhance
from PySide6.QtCore import QObject, QRunnable, Qt, Signal
from PySide6.QtGui import QImage

from .viewer_image_filters import ImageFilter, ORIGINAL
from .viewer_render import qimage_to_pillow


_MAX_PROJECTION_PIXELS = 32 * 1024 * 1024
_STRIP_ROWS = 128


def _tone_table(values: ImageFilter, temperature: float) -> list[int]:
    result = []
    for level in range(256):
        normalized = min(1.0, max(0.0, (level - values.black) / (values.white - values.black)))
        brightened = normalized * (values.brightness / 100)
        contrasted = min(1.0, max(0.0, (brightened - .5) * (values.contrast / 100) + .5))
        corrected = contrasted ** (100 / values.gamma)
        result.append(min(255, round(255 * corrected * temperature)))
    return result


def filter_qimage(source: QImage, values: ImageFilter, cancelled: Event) -> QImage:
    if values == ORIGINAL or source.isNull():
        return QImage(source)
    color_space, dpr = source.colorSpace(), source.devicePixelRatio()
    pixels = source.width() * source.height()
    if pixels > _MAX_PROJECTION_PIXELS:
        scale = sqrt(_MAX_PROJECTION_PIXELS / pixels)
        source = source.scaled(
            max(1, int(source.width() * scale)), max(1, int(source.height() * scale)),
            Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation,
        )
    width, height = source.width(), source.height()
    output = QImage(width, height, QImage.Format.Format_RGBA8888)
    if output.isNull():
        return output
    warmth = values.temperature / 500
    table = _tone_table(values, 1 + warmth) + _tone_table(values, 1) + _tone_table(values, 1 - warmth)
    table += list(range(256))
    stride = width * 4
    destination = output.bits()
    for y in range(0, height, _STRIP_ROWS):
        if cancelled.is_set():
            return QImage()
        rows = min(_STRIP_ROWS, height - y)
        with qimage_to_pillow(source.copy(0, y, width, rows)) as strip:
            with strip.convert("RGBA") as rgba:
                saturated = rgba if values.saturation == 100 else ImageEnhance.Color(rgba).enhance(values.saturation / 100)
                try:
                    with saturated.point(table) as corrected:
                        offset = y * stride
                        destination[offset:offset + rows * stride] = corrected.tobytes()
                finally:
                    if saturated is not rgba:
                        saturated.close()
    output.setDevicePixelRatio(dpr)
    output.setColorSpace(color_space)
    return output


@dataclass(frozen=True)
class _Surface:
    key: int
    image: QImage
    animated: bool


class _FilterTask(QRunnable):
    def __init__(self, values, generation, surfaces, finished):
        super().__init__()
        self.values = values
        self.generation = generation
        self.surfaces = surfaces
        self.finished = finished
        self.cancelled = Event()

    def run(self):
        results = {}
        try:
            for role, surface in self.surfaces.items():
                if self.cancelled.is_set():
                    break
                projected = filter_qimage(surface.image, self.values, self.cancelled)
                results[role] = _Surface(surface.key, projected, surface.animated)
        except (ValueError, RuntimeError, MemoryError, OSError):
            # Keep the original paintable if a display projection cannot be allocated.
            results = {
                role: _Surface(surface.key, QImage(), surface.animated)
                for role, surface in self.surfaces.items()
            }
        self.finished.emit(self.generation, results)


class ViewerFilterProjection(QObject):
    _completed = Signal(int, object)

    def __init__(self, parent, pool):
        super().__init__(parent)
        self._pool = pool
        self._completed.connect(self._publish, Qt.ConnectionType.QueuedConnection)
        self._values = ORIGINAL
        self._generation = 0
        self._original_held = False
        self._closed = False
        self._task = None
        self._requested = {}
        self._paint = {}
        self._results = {}
        self._previous = {}
        self._magnifier = False

    @property
    def enabled(self):
        return not self._closed and not self._original_held and self._values != ORIGINAL

    def set_values(self, values):
        if values == self._values:
            return
        self._values = values
        if values == ORIGINAL:
            self._previous.clear()
        else:
            self._previous.update(self._results)
        self._invalidate()

    def set_original_held(self, held):
        if held == self._original_held:
            return
        self._original_held = held
        self.parent().update()

    def _invalidate(self):
        self._generation += 1
        if self._task is not None:
            self._task.cancelled.set()
        self._requested.clear()
        self._paint.clear()
        self._results.clear()
        self.parent().update()

    def begin_paint(self, *, magnifier):
        self._magnifier = magnifier
        self._paint.clear()

    def select(self, role, image, *, magnifier=False, animated=False):
        if not self.enabled or self._magnifier != magnifier:
            return None
        key = image.cacheKey()
        self._paint[role] = image, key, animated
        surface = self._results.get(role)
        if surface is None:
            surface = self._previous.get(role)
        if surface is not None and (surface.key == key or animated and surface.animated):
            return None if surface.image.isNull() else surface.image
        return None

    def finish_paint(self):
        if not self.enabled:
            return
        self._requested, self._paint = self._paint, {}
        self._results = {role: result for role, result in self._results.items() if role in self._requested}
        self._previous = {role: result for role, result in self._previous.items() if role in self._requested}
        if self._task is not None:
            for role, surface in self._task.surfaces.items():
                if not self._accepts_surface(role, surface):
                    self._task.cancelled.set()
                    break
        self._submit()

    def _accepts_surface(self, role, surface):
        requested = self._requested.get(role)
        return requested is not None and (
            surface.key == requested[1] or surface.animated and requested[2]
        )

    def _submit(self):
        if not self.enabled or self._task is not None:
            return
        surfaces = {}
        for role, (image, key, animated) in self._requested.items():
            result = self._results.get(role)
            if result is not None and result.key == key:
                continue
            snap = QImage(image) if isinstance(image, QImage) else image.toImage()
            surfaces[role] = _Surface(key, snap, animated)
        if surfaces:
            self._task = _FilterTask(self._values, self._generation, surfaces, self._completed)
            self._pool.start(self._task, 100)

    def _publish(self, generation, results):
        cancelled = self._task is not None and self._task.cancelled.is_set()
        self._task = None
        changed = False
        if generation == self._generation and not self._closed and not cancelled:
            for role, surface in results.items():
                if self._accepts_surface(role, surface):
                    self._results[role] = surface
                    self._previous.pop(role, None)
                    changed = True
        if changed:
            self.parent().update()
        self._submit()

    def close(self):
        self._closed = True
        self._previous.clear()
        self._invalidate()
