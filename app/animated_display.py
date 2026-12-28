"""Worker-rendered display frames for the visible slots of the Viewer."""
from __future__ import annotations

from collections import OrderedDict
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass, replace
import logging
from weakref import ref

from PySide6.QtGui import QImage

from .animated_image import AnimatedImage
from .viewer_render import ViewerRenderKey, render_qimage


DISPLAY_FRAME_CACHE_BYTES = 64 * 1024 * 1024  # per visible slot
_DISPLAY_FRAME_CACHE_COUNT = 16
_EXECUTOR = ThreadPoolExecutor(max_workers=2, thread_name_prefix="nivis-animation-display")
_LOG = logging.getLogger("nivisviewer.animation")


@dataclass(frozen=True)
class _FrameRequest:
    index: int
    source: QImage
    key: ViewerRenderKey


def _render_frame(request_ref) -> QImage | None:
    request = request_ref()
    if request is None:
        return None
    image, _ = render_qimage(
        request.source,
        replace(request.key, source_cache_key=int(request.source.cacheKey())),
    )
    if image.isNull():
        return None
    native_format = (
        QImage.Format.Format_ARGB32_Premultiplied
        if image.hasAlphaChannel()
        else QImage.Format.Format_RGB32
    )
    if image.format() != native_format:
        image = image.convertToFormat(native_format)
    image.setDevicePixelRatio(request.key.device_pixel_ratio_milli / 1000.0)
    return image


class AnimatedDisplaySlot:
    """Keep only display pixels matching one visible source and render key."""

    def __init__(self) -> None:
        self._animation: AnimatedImage | None = None
        self._key: ViewerRenderKey | None = None
        self._frames: OrderedDict[int, QImage | None] = OrderedDict()
        self._pending: tuple[_FrameRequest, Future] | None = None
        self._decode_wait: tuple[float, float] | None = None

    def clear(self) -> None:
        if self._pending is not None:
            self._pending[1].cancel()
            self._pending = None
        self._animation = None
        self._decode_wait = None
        self._key = None
        self._frames.clear()

    def _take_completed_frame(self) -> None:
        if self._pending is None or not self._pending[1].done():
            return
        request, future = self._pending
        self._pending = None
        try:
            image = future.result()
        except Exception:
            _LOG.exception("Animated display frame preparation failed")
            image = None
        # Failed frames are remembered without retaining pixels, so paint can
        # keep the last good frame or poster without immediately retrying.
        self._frames[request.index] = image
        while (
            len(self._frames) > _DISPLAY_FRAME_CACHE_COUNT
            or sum(frame.sizeInBytes() for frame in self._frames.values() if frame is not None)
            > DISPLAY_FRAME_CACHE_BYTES
        ):
            self._frames.popitem(last=False)

    def frame_for_paint(
        self, animation: AnimatedImage, key: ViewerRenderKey, now: float,
    ) -> tuple[QImage | None, bool]:
        if animation is not self._animation or key != self._key:
            self.clear()
            self._animation, self._key = animation, key
        self._take_completed_frame()
        # Preserve normal frame timing unless a streaming decode misses its
        # entire display interval. In that case pause the timeline rather
        # than continually chasing a later frame (including across loops).
        if self._decode_wait is not None:
            requested, deadline = self._decode_wait
            if now >= deadline:
                animation.resume_after_decode(requested, now)
                self._decode_wait = None
        index = animation.current_index(now)
        if index in self._frames:
            cached = self._frames[index]
            self._frames.move_to_end(index)
            if cached is not None:
                return cached, True
        fallback = next((frame for frame in reversed(self._frames.values()) if frame is not None), None)
        if index in self._frames:
            return fallback, True
        source, exact = animation.frame_for_paint(index)
        if not exact:
            if not animation.retain_all_frames and self._decode_wait is None:
                self._decode_wait = now, animation.next_change(now)
            return fallback, False
        self._decode_wait = None
        if source is None or source.isNull() or animation.frame_failed(index):
            return fallback, True
        if self._pending is None:
            request = _FrameRequest(index, source, key)
            try:
                future = _EXECUTOR.submit(_render_frame, ref(request))
            except RuntimeError:  # interpreter shutdown
                return fallback, True
            self._pending = request, future
        return fallback, False
