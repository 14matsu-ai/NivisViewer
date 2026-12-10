"""Optional magnifier playback for animated pages (off by default).

ZipPlaFork's magnifier (``ViewerForm.bwMagnifierMaker_DoWork``) builds a
magnified copy of every frame with the magnifier scaling algorithm
(``BitmapEx.CreateNew``) and shows the current frame.  This keeps the same
quality and smooth cursor movement as a static page, at the cost of
"magnified frame size x frame count" memory and a preparation time that grows
with the frame count.  The Viewer therefore only starts such a job when the
user enabled it and the estimate fits the animation frame memory limit.
"""
from __future__ import annotations

from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import replace
import logging
from threading import Event, Lock
from weakref import ref

from PySide6.QtGui import QImage

from .animated_image import AnimatedImage
from .viewer_render import ViewerRenderKey, render_qimage


_LOG = logging.getLogger("nivisviewer.animation")
_EXECUTOR = ThreadPoolExecutor(max_workers=1, thread_name_prefix="nivis-animated-loupe")


DEFAULT_MEMORY_LIMIT_MIB = 2048
MIN_MEMORY_LIMIT_MIB = 256
MAX_MEMORY_LIMIT_MIB = 16384
MEMORY_LIMIT_BYTES = DEFAULT_MEMORY_LIMIT_MIB * 1024 * 1024


def _run_job(job_ref) -> None:
    # A cancelled executor entry can remain in the queue until the worker
    # wakes. It must not retain the discarded job or its compressed payload.
    job = job_ref()
    if job is not None:
        job._run()


def set_memory_limit_mib(mib: int) -> None:
    """Per-image limit for pre-rendered magnifier frames (own setting)."""
    global MEMORY_LIMIT_BYTES
    mib = min(MAX_MEMORY_LIMIT_MIB, max(MIN_MEMORY_LIMIT_MIB, int(mib)))
    MEMORY_LIMIT_BYTES = mib * 1024 * 1024


def magnified_frames_bytes(key: ViewerRenderKey, animation: AnimatedImage) -> int:
    return max(1, key.target_width) * max(1, key.target_height) * 4 * animation.frame_count


def fits_frame_memory_limit(key: ViewerRenderKey, animation: AnimatedImage) -> bool:
    needed = magnified_frames_bytes(key, animation)
    if needed <= MEMORY_LIMIT_BYTES:
        return True
    # One line per magnifier preparation decision, not per frame or paint.
    _LOG.info(
        "Animated magnifier skipped: needs %d MiB for %d frames, limit %d MiB",
        needed // (1024 * 1024), animation.frame_count, MEMORY_LIMIT_BYTES // (1024 * 1024),
    )
    return False


class AnimatedMagnifierJob:
    """Background magnification of all frames for one magnifier artifact key."""

    def __init__(self, animation: AnimatedImage, key: ViewerRenderKey) -> None:
        self.animation = animation
        self.key = key
        self._cancelled = Event()
        self._lock = Lock()
        self._frames: tuple[QImage, ...] | None = None
        self._finished = False
        self._future: Future | None = None

    @property
    def finished(self) -> bool:
        with self._lock:
            return self._finished

    @property
    def frames(self) -> tuple[QImage, ...] | None:
        with self._lock:
            return self._frames

    def start(self) -> None:
        with self._lock:
            if self._finished or self._future is not None:
                return
            try:
                self._future = _EXECUTOR.submit(_run_job, ref(self))
            except RuntimeError:
                self._finished = True

    def cancel(self) -> None:
        with self._lock:
            self._cancelled.set()
            self._frames = None
            future = self._future
            self._finished = True
        if future is not None:
            future.cancel()

    def frame_at(self, now: float) -> QImage | None:
        frames = self.frames
        if not frames:
            return None
        index = self.animation.current_index(now)
        return frames[index] if index < len(frames) else frames[-1]

    def _run(self) -> None:
        rendered: list[QImage] = []
        dpr = max(1.0, self.key.device_pixel_ratio_milli / 1000.0)
        try:
            if self._cancelled.is_set():
                return
            for frame in self.animation.iter_frames(self._cancelled):
                if self._cancelled.is_set():
                    return
                image, _resized = render_qimage(
                    frame, replace(self.key, source_cache_key=int(frame.cacheKey())),
                )
                image.setDevicePixelRatio(dpr)
                rendered.append(image)
            with self._lock:
                if not self._cancelled.is_set() and len(rendered) == self.animation.frame_count:
                    self._frames = tuple(rendered)
        except Exception:
            _LOG.exception("Animated magnifier preparation failed")
        finally:
            with self._lock:
                self._finished = True
