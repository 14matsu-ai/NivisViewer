"""Animated GIF / WebP / PNG playback source for the Viewer.

Modeled on ZipPlaFork's ``BitmapEx`` / ``GifProvider`` (``ImageLoader.cs``):

* the compressed payload is kept and frames are decoded only when first
  needed, then retained;
* per-frame delays come from the container headers, so the timeline is known
  before any frame beyond the first is decoded;
* a delay shorter than 1/150 s is treated as 0.1 s (ZipPla's DelayMinimum /
  DelayDefault rule);
* the current frame is derived from the time elapsed since the page became
  visible, modulo the total period;
* a frame that cannot be decoded is replaced by the last good frame instead
  of stopping playback;
* the memory estimate is width x height x bytes-per-pixel x frame count.

Unlike ZipPla, frames are decoded on a small background pool so painting never
waits for a decoder, and an animation whose full frame set would exceed
``RETAINED_FRAME_LIMIT_BYTES`` keeps only a short sliding window of frames and
re-decodes from the start on each loop instead of retaining every frame.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import io
import logging
from threading import Lock
from time import monotonic
from typing import Callable

from PIL import Image, ImageOps
from PySide6.QtGui import QImage

from .image_adjustments import apply_image_adjustments
from .supported_formats import PNG_EXTENSIONS
from .thumbnail_render import pil_to_qimage


_LOG = logging.getLogger("nivisviewer.animation")

ANIMATED_SUFFIXES = PNG_EXTENSIONS | {".gif", ".webp"}
DELAY_MINIMUM_SECONDS = 1.0 / 150.0
DELAY_DEFAULT_SECONDS = 0.1
DEFAULT_RETAINED_FRAME_LIMIT_MIB = 256
MIN_RETAINED_FRAME_LIMIT_MIB = 16
MAX_RETAINED_FRAME_LIMIT_MIB = 4096
RETAINED_FRAME_LIMIT_BYTES = DEFAULT_RETAINED_FRAME_LIMIT_MIB * 1024 * 1024
STREAMING_LOOKAHEAD_FRAMES = 4
MAX_ANIMATION_PAYLOAD_BYTES = 512 * 1024 * 1024
# Frames decoded per background task.  Painting resubmits while it still
# needs a frame, so exit never waits on a long catch-up decode.
FRAMES_PER_DECODE_TASK = 8
_BYTES_PER_PIXEL = 4

_EXECUTOR = ThreadPoolExecutor(max_workers=2, thread_name_prefix="nivis-animation")


def set_retained_frame_limit_mib(mib: int) -> None:
    """User setting: frames per animation kept in memory before streaming.

    Applies to animations opened afterwards; an open animation keeps the
    limit it was created with so cache accounting stays balanced.
    """
    global RETAINED_FRAME_LIMIT_BYTES
    value = max(MIN_RETAINED_FRAME_LIMIT_MIB, min(MAX_RETAINED_FRAME_LIMIT_MIB, int(mib)))
    RETAINED_FRAME_LIMIT_BYTES = value * 1024 * 1024


# --------------------------------------------------------------------------
# Header timing parsers (no pixel decoding)
# --------------------------------------------------------------------------

def _gif_delays_ms(data: bytes) -> list[int] | None:
    if len(data) < 13 or data[:6] not in (b"GIF87a", b"GIF89a"):
        return None
    offset = 13
    packed = data[10]
    if packed & 0x80:
        offset += 3 * (2 ** ((packed & 0x07) + 1))
    delays: list[int] = []
    pending_delay: int | None = None

    def skip_sub_blocks(position: int) -> int:
        while position < len(data):
            size = data[position]
            position += 1
            if size == 0:
                return position
            position += size
        return position

    while offset < len(data):
        marker = data[offset]
        if marker == 0x3B:  # trailer
            break
        if marker == 0x21:  # extension
            if offset + 2 > len(data):
                break
            label = data[offset + 1]
            if label == 0xF9 and offset + 8 <= len(data) and data[offset + 2] >= 4:
                pending_delay = int.from_bytes(data[offset + 4:offset + 6], "little") * 10
            offset = skip_sub_blocks(offset + 2)
            continue
        if marker == 0x2C:  # image descriptor
            if offset + 10 > len(data):
                break
            local_packed = data[offset + 9]
            offset += 10
            if local_packed & 0x80:
                offset += 3 * (2 ** ((local_packed & 0x07) + 1))
            offset += 1  # LZW minimum code size
            offset = skip_sub_blocks(offset)
            delays.append(pending_delay if pending_delay is not None else 0)
            pending_delay = None
            continue
        break  # unknown block: keep what was parsed
    return delays or None


def _webp_delays_ms(data: bytes) -> list[int] | None:
    if len(data) < 12 or data[:4] != b"RIFF" or data[8:12] != b"WEBP":
        return None
    offset = 12
    delays: list[int] = []
    while offset + 8 <= len(data):
        chunk = data[offset:offset + 4]
        length = int.from_bytes(data[offset + 4:offset + 8], "little")
        payload = offset + 8
        if chunk == b"ANMF" and payload + 16 <= len(data):
            delays.append(int.from_bytes(data[payload + 12:payload + 15], "little"))
        offset = payload + length + (length & 1)
    return delays or None


def _png_delays_ms(data: bytes) -> list[int] | None:
    if not data.startswith(b"\x89PNG\r\n\x1a\n"):
        return None
    offset = 8
    delays: list[int] = []
    animated = False
    while offset + 12 <= len(data):
        length = int.from_bytes(data[offset:offset + 4], "big")
        chunk = data[offset + 4:offset + 8]
        payload = offset + 8
        end = payload + length + 4  # CRC
        if end > len(data):
            return None
        if chunk == b"acTL":
            if animated or length != 8:
                return None
            animated = True
        elif chunk == b"fcTL":
            if not animated or length != 26:
                return None
            numerator = int.from_bytes(data[payload + 20:payload + 22], "big")
            denominator = int.from_bytes(data[payload + 22:payload + 24], "big") or 100
            delays.append(round(numerator * 1000 / denominator))
        elif chunk == b"IEND":
            return delays or None
        offset = end
    return None


def read_animation_delays_ms(data: bytes, suffix: str) -> list[int] | None:
    """Return raw per-frame delays from container headers, or None."""
    suffix = suffix.casefold()
    try:
        if suffix == ".gif":
            return _gif_delays_ms(data)
        if suffix == ".webp":
            return _webp_delays_ms(data)
        if suffix in PNG_EXTENSIONS:
            return _png_delays_ms(data)
    except Exception:
        return None
    return None


def normalize_delay_seconds(delay_ms: int) -> float:
    seconds = max(0, int(delay_ms)) / 1000.0
    return seconds if seconds >= DELAY_MINIMUM_SECONDS else DELAY_DEFAULT_SECONDS


# --------------------------------------------------------------------------
# Animated image
# --------------------------------------------------------------------------

class AnimatedImage:
    """Lazily decoded frame sequence with a ZipPla-style playback timeline."""

    def __init__(
        self,
        data: bytes,
        delays_seconds: tuple[float, ...],
        size: tuple[int, int],
        *,
        adjustments: tuple[float, float, float] = (1.0, 1.0, 1.0),
        retained_frame_limit_bytes: int | None = None,
        frame_offset: int = 0,
        clock: Callable[[], float] = monotonic,
    ) -> None:
        if len(delays_seconds) < 2:
            raise ValueError("an animation needs at least two frames")
        self._data = data
        self.delays = tuple(float(delay) for delay in delays_seconds)
        self.frame_count = len(self.delays)
        self.period = sum(self.delays)
        self.size = (max(1, int(size[0])), max(1, int(size[1])))
        self.adjustments = tuple(adjustments)
        # Container frames before the timeline (an APNG default image that is
        # not part of the animation).
        self._frame_offset = max(0, int(frame_offset))
        self._clock = clock
        if retained_frame_limit_bytes is None:
            retained_frame_limit_bytes = RETAINED_FRAME_LIMIT_BYTES
        frame_bytes = self.size[0] * self.size[1] * _BYTES_PER_PIXEL
        self.estimated_frame_bytes = frame_bytes * self.frame_count
        self.retain_all_frames = self.estimated_frame_bytes <= retained_frame_limit_bytes
        retained = (
            self.estimated_frame_bytes
            if self.retain_all_frames
            else frame_bytes * (STREAMING_LOOKAHEAD_FRAMES + 2)
        )
        # Fixed for the object's lifetime so cache ledgers stay balanced.
        self.retained_bytes_estimate = len(data) + retained
        self._lock = Lock()
        self._frames: dict[int, QImage] = {}
        self._last_frame: tuple[int, QImage] | None = None
        self._decoder: Image.Image | None = None
        self._decoder_stream: io.BytesIO | None = None
        self._decoder_index = -1
        self._wanted = 0
        self._busy = False
        self._closed = False
        self._failed_frames: set[int] = set()
        self._started_at: float | None = None

    # -- timeline ---------------------------------------------------------

    @property
    def started(self) -> bool:
        return self._started_at is not None

    def start(self, now: float | None = None) -> None:
        self._started_at = self._clock() if now is None else float(now)

    def stop(self) -> None:
        self._started_at = None

    def resume_after_decode(self, requested: float, now: float) -> None:
        """Keep an overdue streaming request on its own frame until decoded."""
        if self._started_at is not None and self._started_at <= requested:
            self._started_at += now - requested

    def frame_failed(self, index: int) -> bool:
        with self._lock:
            return index in self._failed_frames

    def _elapsed_in_period(self, now: float) -> float:
        if self._started_at is None or self.period <= 0:
            return 0.0
        return (now - self._started_at) % self.period

    def current_index(self, now: float | None = None) -> int:
        if self._started_at is None:
            return 0
        remaining = self._elapsed_in_period(self._clock() if now is None else now)
        for index, delay in enumerate(self.delays):
            remaining -= delay
            if remaining < 0:
                return index
        return 0

    def next_change(self, now: float | None = None) -> float:
        """Absolute time of the next frame change (``now`` if not started)."""
        now = self._clock() if now is None else now
        if self._started_at is None:
            return now
        remaining = self._elapsed_in_period(now)
        for delay in self.delays:
            remaining -= delay
            if remaining < 0:
                return now - remaining
        return now

    # -- frames -----------------------------------------------------------

    @property
    def decoded_frame_count(self) -> int:
        with self._lock:
            return len(self._frames)

    def frame_for_paint(self, index: int) -> tuple[QImage | None, bool]:
        """Return (frame to draw, exact) without blocking on a decoder.

        When ``index`` is not decoded yet the most recent decoded frame is
        returned with ``exact=False`` and a background decode is requested.
        """
        index = max(0, min(self.frame_count - 1, int(index)))
        with self._lock:
            if self._closed:
                return None, True
            frame = self._frames.get(index)
            if frame is not None:
                self._last_frame = (index, frame)
                return frame, True
            fallback = self._last_frame[1] if self._last_frame is not None else None
            if index in self._failed_frames:
                # Undecodable frame: keep showing the previous one (ZipPla
                # substitutes an error image) without retrying every paint.
                return fallback, True
            self._wanted = index
            if not self._busy:
                self._busy = True
                submit = True
            else:
                submit = False
        if submit:
            try:
                _EXECUTOR.submit(self._decode_until_wanted)
            except RuntimeError:  # interpreter shutting down
                with self._lock:
                    self._busy = False
        return fallback, False

    def release_frames(self) -> None:
        """Drop decoded frames; they are re-decoded if shown again."""
        with self._lock:
            self._frames.clear()
            self._last_frame = None
            self._close_decoder_locked()

    def close(self) -> None:
        with self._lock:
            self._closed = True
            self._frames.clear()
            self._last_frame = None
            self._close_decoder_locked()

    def _close_decoder_locked(self) -> None:
        decoder, stream = self._decoder, self._decoder_stream
        self._decoder = None
        self._decoder_stream = None
        self._decoder_index = -1
        if self._busy:
            # The worker owns the open decoder; it notices the reset and
            # closes its local references itself.
            return
        if decoder is not None:
            decoder.close()
        if stream is not None:
            stream.close()

    def _decode_until_wanted(self) -> None:
        decoder: Image.Image | None = None
        stream: io.BytesIO | None = None
        try:
            while True:
                with self._lock:
                    if self._closed:
                        return
                    wanted = self._wanted
                    if wanted in self._frames:
                        return
                    decoder, stream = self._decoder, self._decoder_stream
                    position = self._decoder_index
                if decoder is None or position >= wanted:
                    if decoder is not None:
                        decoder.close()
                    if stream is not None:
                        stream.close()
                    stream = io.BytesIO(self._data)
                    decoder = Image.open(stream)
                    position = -1
                    with self._lock:
                        self._decoder, self._decoder_stream = decoder, stream
                        self._decoder_index = -1
                stop = wanted if self.retain_all_frames else min(
                    self.frame_count - 1, wanted + STREAMING_LOOKAHEAD_FRAMES)
                orientation = decoder.getexif().get(0x0112, 1)
                stop = min(stop, position + FRAMES_PER_DECODE_TASK)
                for frame_index in range(position + 1, stop + 1):
                    with self._lock:
                        if self._closed or self._decoder is not decoder:
                            return
                    qimage = self._decode_frame(decoder, frame_index, orientation)
                    with self._lock:
                        if self._closed or self._decoder is not decoder:
                            return
                        self._decoder_index = frame_index
                        if qimage is not None:
                            self._frames[frame_index] = qimage
                        if not self.retain_all_frames:
                            # Never evict a just-completed frame merely because
                            # the playback clock is ahead of the decoder.
                            anchor = min(frame_index, self._wanted)
                            low = anchor - 1
                            high = anchor + STREAMING_LOOKAHEAD_FRAMES
                            for old in [i for i in self._frames if not low <= i <= high]:
                                self._frames.pop(old, None)
                return
        except Exception:
            _LOG.exception("Animated frame decode failed")
        finally:
            with self._lock:
                self._busy = False
                orphaned = decoder is not None and self._decoder is not decoder
            if orphaned:
                decoder.close()
                if stream is not None:
                    stream.close()

    def iter_frames(self, cancelled=None):
        """Yield every frame from a private decoder (playback is unaffected).

        Used to pre-render magnified copies of all frames.  An undecodable
        frame repeats the previous one; ``cancelled`` (an Event) stops early.
        """
        if cancelled is not None and cancelled.is_set():
            return
        previous: QImage | None = None
        with io.BytesIO(self._data) as stream, Image.open(stream) as decoder:
            orientation = decoder.getexif().get(0x0112, 1)
            for index in range(self.frame_count):
                if cancelled is not None and cancelled.is_set():
                    return
                frame = self._decode_frame(decoder, index, orientation)
                if frame is None:
                    frame = previous
                if frame is None:
                    return
                previous = frame
                yield frame

    def _decode_frame(
        self,
        decoder: Image.Image,
        index: int,
        orientation: int,
    ) -> QImage | None:
        try:
            decoder.seek(index + self._frame_offset)
            frame = decoder.convert("RGBA")
            if orientation not in (None, 1):
                rotated = ImageOps.exif_transpose(frame)
                if rotated is not frame:
                    frame.close()
                    frame = rotated
            adjusted = apply_image_adjustments(frame, self.adjustments)
            try:
                return pil_to_qimage(adjusted)
            finally:
                if adjusted is not frame:
                    adjusted.close()
                frame.close()
        except Exception:
            if index not in self._failed_frames:
                self._failed_frames.add(index)
                _LOG.warning("Animated frame could not be decoded index=%d", index)
            return None


def create_animated_image(
    data: bytes | None,
    suffix: str,
    size: tuple[int, int],
    *,
    adjustments: tuple[float, float, float] = (1.0, 1.0, 1.0),
) -> AnimatedImage | None:
    """Build an animation if ``data`` holds two or more frames, else None."""
    if not data or len(data) > MAX_ANIMATION_PAYLOAD_BYTES:
        return None
    suffix = suffix.casefold()
    if suffix not in ANIMATED_SUFFIXES:
        return None
    is_png = suffix in PNG_EXTENSIONS
    try:
        with io.BytesIO(data) as stream, Image.open(stream) as image:
            frame_count = int(getattr(image, "n_frames", 1))
            frame_offset = int(is_png and bool(image.info.get("default_image")))
    except Exception:
        return None
    if frame_count < 2:
        return None
    raw = read_animation_delays_ms(data, suffix) or []
    if is_png:
        # Pillow includes the optional default image in n_frames. Require
        # a real frame-control chunk for every animation frame.
        frame_count -= frame_offset
        if frame_count < 2 or len(raw) != frame_count:
            return None
    elif len(raw) < frame_count:
        raw = raw + [0] * (frame_count - len(raw))
    delays = tuple(normalize_delay_seconds(delay) for delay in raw[:frame_count])
    try:
        return AnimatedImage(
            data, delays, size, adjustments=adjustments, frame_offset=frame_offset,
        )
    except Exception:
        return None
