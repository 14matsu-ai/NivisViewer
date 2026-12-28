from __future__ import annotations
from .raster_execution_budget import SourceRequestToken, source_request_token
from .cloud_files import require_local, local_image_candidate, walk_local_files, OnlineOnlyError

from .i18n import tr
from . import pillow_plugins  # noqa: F401 - registers the JXL Pillow decoder


import io
import os
import re
import threading
import zipfile
from collections import OrderedDict
from contextlib import ExitStack
from abc import ABC, abstractmethod
from dataclasses import dataclass, replace
from math import ceil
from pathlib import Path

from natsort import natsorted
from PIL import Image, ImageOps
from PySide6.QtCore import QByteArray, QBuffer, QIODevice, QSize
from PySide6.QtGui import QImage, QImageIOHandler, QImageReader
from .qt_image_reader import read_qimage
from .recycle_selection import RecyclePathHolds

from .archive_backend import (
    ArchiveEntry,
    ArchiveBackendError,
    ArchiveErrorCode,
    ArchiveListing,
    MAX_IMAGE_ENTRY_BYTES,
    select_image_entries,
)
from .archive_backend_registry import list_archive_with_reader
from .supported_formats import (
    ARCHIVE_EXTENSIONS,
    ENABLED_BOOK_FILE_EXTENSIONS as BOOK_FILE_EXTENSIONS,
    CREATIVE_PROJECT_EXTENSIONS,
    EXTERNAL_ARCHIVE_EXTENSIONS,
    ENABLED_IMAGE_EXTENSIONS as IMAGE_EXTENSIONS,
    PDF_EXTENSIONS,
    PNG_EXTENSIONS,
    PSD_EXTENSIONS,
    XCF_EXTENSIONS,
    ZIP_ARCHIVE_EXTENSIONS,
)
from .creative_image_decoder import (
    XCF_HEADER_READ_BYTES,
    decode_creative_image,
    decode_creative_thumbnail,
    probe_creative_image_size,
    probe_xcf_size_from_header,
)
from .folder_cover import is_cover_artifact_name
from .webp_metadata import probe_webp_size
from .psd_decoder import (
    PSD_HEADER_SIZE,
    decode_psd_image,
    decode_psd_thumbnail,
    probe_psd_size_from_header,
)

SUPPORTED_EXTENSIONS = IMAGE_EXTENSIONS
JpegMaximumSize = tuple[int | None, int | None]

_PILLOW_FORMAT_BY_SUFFIX = {
    ".jpg": "JPEG",
    ".jpeg": "JPEG",
    **dict.fromkeys(PNG_EXTENSIONS, "PNG"),
    ".webp": "WEBP",
    ".avif": "AVIF",
    ".bmp": "BMP",
    ".gif": "GIF",
    ".tif": "TIFF",
    ".tiff": "TIFF",
    ".ico": "ICO",
}
_ANIMATION_PROBE_BYTES = 1024 * 1024


def _orient_first_frame(image: Image.Image, *, animated: bool) -> Image.Image:
    """Transfer a loaded static PNG's pixels without a full-raster copy.

    Callers own the input stream and close it before returning the image.
    Animated formats retain the detached first-frame behavior.
    """
    if image.format == "PNG" and not animated:
        ImageOps.exif_transpose(image, in_place=True)
        return image
    return ImageOps.exif_transpose(image)


def _pillow_formats_for_image(image_id: str, data: bytes) -> tuple[str, ...] | None:
    """Limit Pillow's malformed-file scan while keeping common mislabels readable."""
    prefix = data[:16]
    detected = None
    if prefix.startswith(b"\x89PNG\r\n\x1a\n"):
        detected = "PNG"
    elif prefix.startswith(b"\xff\xd8\xff"):
        detected = "JPEG"
    elif prefix.startswith((b"GIF87a", b"GIF89a")):
        detected = "GIF"
    elif prefix.startswith(b"BM"):
        detected = "BMP"
    elif prefix.startswith((b"II*\x00", b"MM\x00*")):
        detected = "TIFF"
    elif prefix.startswith(b"\x00\x00\x01\x00"):
        detected = "ICO"
    elif prefix.startswith(b"RIFF") and prefix[8:12] == b"WEBP":
        detected = "WEBP"
    elif prefix[4:8] == b"ftyp" and prefix[8:12] in {
        b"avif", b"avis", b"mif1", b"msf1",
    }:
        detected = "AVIF"
    declared = _PILLOW_FORMAT_BY_SUFFIX.get(Path(image_id).suffix.casefold())
    format_hint = detected or declared
    return (format_hint,) if format_hint is not None else None


def _probe_raster_header_size(stream, image_id: str) -> tuple[int, int] | None:
    """Read geometry without Qt image handlers or a pixel allocation.

    Explicit codec selection also avoids generic Pillow plugin discovery on
    malformed input. Unknown formats leave geometry to the real decoder.
    """
    prefix = stream.read(16)
    stream.seek(0)
    formats = _pillow_formats_for_image(image_id, prefix)
    if formats is None:
        return None
    with Image.open(stream, formats=formats) as image:
        width, height = image.size
        # Preserve Qt PNG's raw geometry hint. PNG.getexif() may load the
        # entire raster to find late EXIF; the actual decoder owns that work.
        orientation = 1 if image.format == 'PNG' else image.getexif().get(274, 1)
        if orientation in {5, 6, 7, 8}:
            width, height = height, width
        return (width, height) if width > 0 and height > 0 else None


def jpeg_decode_target_size(
    logical_size: tuple[int, int],
    maximum_size: JpegMaximumSize,
) -> tuple[int, int]:
    """Return an aspect-preserving JPEG target for optional axis bounds.

    ``None`` leaves that axis unconstrained.  With no constrained axis the
    logical source size is returned, which keeps callers that deliberately
    request a full decode safe without inventing an arbitrary limit.
    """

    logical_width = max(1, int(logical_size[0]))
    logical_height = max(1, int(logical_size[1]))
    maximum_width = (
        None
        if maximum_size[0] is None
        else max(1, int(maximum_size[0]))
    )
    maximum_height = (
        None
        if maximum_size[1] is None
        else max(1, int(maximum_size[1]))
    )
    scale = 1.0
    if maximum_width is not None:
        scale = min(scale, maximum_width / logical_width)
    if maximum_height is not None:
        scale = min(scale, maximum_height / logical_height)

    target_width = max(1, round(logical_width * scale))
    target_height = max(1, round(logical_height * scale))
    if maximum_width is not None:
        target_width = min(target_width, maximum_width)
    if maximum_height is not None:
        target_height = min(target_height, maximum_height)
    return target_width, target_height


def jpeg_native_reduction_size(
    logical_size: tuple[int, int],
    maximum_size: JpegMaximumSize,
) -> tuple[int, int]:
    """Estimate Pillow/libjpeg's retained 1/2, 1/4, or 1/8 tier.

    ``Image.draft`` chooses a native decoder reduction whose result remains
    large enough for the requested target.  Folder Viewer keeps that tier as
    its reusable source instead of performing a second exact resize, so cache
    admission must budget the native dimensions rather than the smaller final
    target.
    """

    logical_width = max(1, int(logical_size[0]))
    logical_height = max(1, int(logical_size[1]))
    target_width, target_height = jpeg_decode_target_size(
        (logical_width, logical_height),
        maximum_size,
    )
    for divisor in (8, 4, 2, 1):
        reduced = (
            max(1, ceil(logical_width / divisor)),
            max(1, ceil(logical_height / divisor)),
        )
        if reduced[0] >= target_width and reduced[1] >= target_height:
            return reduced
    return logical_width, logical_height


def qt_jpeg_compatible_request_size(
    logical_size: tuple[int, int],
    maximum_size: JpegMaximumSize,
) -> tuple[int, int]:
    """Choose the smallest sufficient Qt/libjpeg M/8 request raster.

    The ZIP backend uses QImageReader/libjpeg rather than Pillow's
    ``Image.draft`` path.  Keep its request and its cache estimate on the same
    floor-based 1/8..8/8 tier so a request never silently becomes undersized
    or reserves a different raster than the decoder returns.
    """

    logical_width = max(1, int(logical_size[0]))
    logical_height = max(1, int(logical_size[1]))
    target_width, target_height = jpeg_decode_target_size(
        (logical_width, logical_height),
        maximum_size,
    )
    for numerator in range(1, 9):
        reduced = (
            max(1, logical_width * numerator // 8),
            max(1, logical_height * numerator // 8),
        )
        if reduced[0] >= target_width and reduced[1] >= target_height:
            return reduced
    return logical_width, logical_height


def _read_image_file_bytes(
    path: str | Path,
    *,
    maximum_bytes: int | None = None,
) -> bytes:
    """Read a local image without preventing rename/delete on Windows."""
    target = Path(path)
    require_local(target)
    if os.name != "nt":
        with target.open("rb") as file:
            return file.read() if maximum_bytes is None else file.read(maximum_bytes)

    import ctypes
    import msvcrt
    from ctypes import wintypes

    create_file = ctypes.windll.kernel32.CreateFileW
    create_file.argtypes = (
        wintypes.LPCWSTR,
        wintypes.DWORD,
        wintypes.DWORD,
        wintypes.LPVOID,
        wintypes.DWORD,
        wintypes.DWORD,
        wintypes.HANDLE,
    )
    create_file.restype = wintypes.HANDLE
    handle = create_file(
        str(target),
        0x80000000,  # GENERIC_READ
        0x00000001 | 0x00000002 | 0x00000004,  # SHARE_READ | WRITE | DELETE
        None,
        3,  # OPEN_EXISTING
        0x00000080,  # FILE_ATTRIBUTE_NORMAL
        None,
    )
    if handle == wintypes.HANDLE(-1).value:
        raise OSError(ctypes.get_last_error(), tr('画像を開けません: {p0}', p0=target))
    try:
        file_descriptor = msvcrt.open_osfhandle(
            int(handle),
            os.O_RDONLY | os.O_BINARY,
        )
    except Exception:
        ctypes.windll.kernel32.CloseHandle(handle)
        raise
    with os.fdopen(file_descriptor, "rb") as file:
        return file.read() if maximum_bytes is None else file.read(maximum_bytes)


def _probe_animation_from_header(
    data: bytes,
    suffix: str,
) -> bool | None:
    """Detect PNG/WebP animation without decoding or reading the payload."""

    if suffix in PNG_EXTENSIONS:
        if not data.startswith(b"\x89PNG\r\n\x1a\n"):
            return None
        offset = 8
        while offset + 12 <= len(data):
            length = int.from_bytes(data[offset:offset + 4], "big")
            chunk = data[offset + 4:offset + 8]
            if chunk == b"acTL":
                return True
            if chunk == b"IDAT" or chunk == b"IEND":
                return False
            next_offset = offset + 12 + length
            if next_offset > len(data):
                return None
            offset = next_offset
        return None
    if suffix != ".webp" or len(data) < 12:
        return None
    if data[:4] != b"RIFF" or data[8:12] != b"WEBP":
        return None
    offset = 12
    while offset + 8 <= len(data):
        chunk = data[offset:offset + 4]
        length = int.from_bytes(data[offset + 4:offset + 8], "little")
        payload = offset + 8
        if chunk == b"VP8X":
            if payload >= len(data):
                return None
            return bool(data[payload] & 0x02)
        if chunk in {b"VP8 ", b"VP8L", b"ANIM", b"ANMF"}:
            return False
        next_offset = payload + length + (length & 1)
        if next_offset > len(data):
            return None
        offset = next_offset
    return None


def _read_webp_qimage(data: bytes) -> QImage | None:
    buffer = QBuffer()
    buffer.setData(QByteArray(data))
    if not buffer.open(QIODevice.OpenModeFlag.ReadOnly):
        return None
    reader = QImageReader(buffer, b"webp")
    try:
        reader.setAutoTransform(True)
        image = read_qimage(reader)
    finally:
        # The codec handler can retain the device. Tear it down while the
        # QBuffer and its QByteArray are still alive, before closing the IO.
        reader.setDevice(None)
        del reader
        buffer.close()
    # QImageReader returns an owning QImage value. Its shared pixel allocation
    # survives handler/device destruction; another full raster copy is redundant.
    return None if image.isNull() else image


def _read_static_webp_qimage(data: bytes) -> QImage | None:
    """Use Qt for ordinary static WebP, retaining Pillow's EXIF fallback.

    The WebP Qt plugin does not promise Pillow-compatible EXIF transforms.
    Inspect metadata without decoding pixels and leave rotated/mirrored,
    animated, and unrecognized payloads on the existing Pillow path.
    """
    if _probe_animation_from_header(data, ".webp") is not False:
        return None
    offset = 12
    while offset + 8 <= len(data):
        chunk = data[offset:offset + 4]
        length = int.from_bytes(data[offset + 4:offset + 8], "little")
        end = offset + 8 + length
        if end > len(data):
            return None
        if chunk == b"EXIF":
            try:
                with Image.open(io.BytesIO(data), formats=("WEBP",)) as header:
                    if int(header.getexif().get(274, 1)) != 1:
                        return None
            except Exception:
                return None
            break
        offset = end + (length & 1)
    return _read_webp_qimage(data)


def _read_jpeg_qimage_at_most(
    data: bytes,
    maximum_size: JpegMaximumSize,
) -> tuple[QImage, tuple[int, int]] | None:
    """Decode a JPEG near its display size using the decoder's scale path."""
    try:
        with Image.open(io.BytesIO(data)) as header:
            raw_width, raw_height = header.size
            orientation = int(header.getexif().get(274, 1))
    except Exception:
        return None
    if raw_width <= 0 or raw_height <= 0:
        return None

    swaps_axes = orientation in {5, 6, 7, 8}
    logical_size = (
        (raw_height, raw_width)
        if swaps_axes
        else (raw_width, raw_height)
    )
    logical_target = jpeg_decode_target_size(logical_size, maximum_size)
    raw_target = (
        (logical_target[1], logical_target[0])
        if swaps_axes
        else logical_target
    )

    buffer = QBuffer()
    buffer.setData(QByteArray(data))
    if not buffer.open(QIODevice.OpenModeFlag.ReadOnly):
        return None
    reader = QImageReader(buffer, b"jpeg")
    reader.setAutoTransform(True)
    reader.setScaledSize(QSize(*raw_target))
    image = read_qimage(reader)
    buffer.close()
    if image.isNull():
        return None
    return image, logical_size


def _read_folder_jpeg_qimage_at_most(
    data: bytes,
    maximum_size: JpegMaximumSize,
) -> tuple[QImage, tuple[int, int]] | None:
    """Decode a folder JPEG without entering Qt's GUI-shared plugin loader.

    Folder Viewer work can overlap Browser QIcon painting.  On Windows and the
    offscreen platform, a worker-side ``QImageReader.read()`` can deadlock with
    that GUI-side lazy icon/plugin work.  Pillow uses its libjpeg decoder
    entirely inside the worker; ``draft`` requests native JPEG reduction and
    ``thumbnail`` finishes the exact bound before the detached QImage copy is
    created.
    """

    try:
        with Image.open(io.BytesIO(data)) as image:
            raw_width, raw_height = image.size
            orientation = int(image.getexif().get(274, 1))
            if raw_width <= 0 or raw_height <= 0:
                return None
            swaps_axes = orientation in {5, 6, 7, 8}
            logical_size = (
                (raw_height, raw_width)
                if swaps_axes
                else (raw_width, raw_height)
            )
            logical_target = jpeg_decode_target_size(
                logical_size,
                maximum_size,
            )
            raw_target = (
                (logical_target[1], logical_target[0])
                if swaps_axes
                else logical_target
            )
            image.draft("RGB", raw_target)
            image.load()
            prepared = (
                ImageOps.exif_transpose(image)
                if orientation in {2, 3, 4, 5, 6, 7, 8}
                else image
            )
            try:
                prepared.thumbnail(
                    logical_target,
                    Image.Resampling.LANCZOS,
                    reducing_gap=2.0,
                )
                from .thumbnail_render import pil_to_qimage

                qimage = pil_to_qimage(prepared)
            finally:
                if prepared is not image:
                    prepared.close()
    except Exception:
        return None
    if qimage.isNull():
        return None
    return qimage, logical_size


def _read_folder_compatible_jpeg_at_most(
    data: bytes,
    maximum_size: JpegMaximumSize,
) -> tuple[QImage, tuple[int, int]] | None:
    """Decode a folder JPEG to its native libjpeg preview tier.

    Unlike ``_read_folder_jpeg_qimage_at_most``, this path intentionally does
    not resize the draft result to the exact display bound.  Pillow/libjpeg
    therefore performs only its native 1/2, 1/4, or 1/8 reduction and the
    Viewer can retain that preview as a reusable decoded source.
    """

    try:
        with Image.open(io.BytesIO(data)) as image:
            raw_width, raw_height = image.size
            orientation = int(image.getexif().get(274, 1))
            if raw_width <= 0 or raw_height <= 0:
                return None
            swaps_axes = orientation in {5, 6, 7, 8}
            logical_size = (
                (raw_height, raw_width)
                if swaps_axes
                else (raw_width, raw_height)
            )
            logical_target = jpeg_decode_target_size(
                logical_size,
                maximum_size,
            )
            raw_target = (
                (logical_target[1], logical_target[0])
                if swaps_axes
                else logical_target
            )
            image.draft("RGB", raw_target)
            image.load()
            prepared = (
                ImageOps.exif_transpose(image)
                if orientation in {2, 3, 4, 5, 6, 7, 8}
                else image
            )
            try:
                prepared.load()
                from .thumbnail_render import pil_to_qimage

                qimage = pil_to_qimage(prepared)
            finally:
                if prepared is not image:
                    prepared.close()
    except Exception:
        return None
    if qimage.isNull():
        return None
    return qimage, logical_size


def _jpeg_buffer_geometry(data: QByteArray | bytes | bytearray) -> tuple[int, int, bool] | None:
    """Skip JPEG segments in the existing payload, without decoding pixels.

    APP/ICC data can exceed a prefix limit. Only an EXIF APP1 segment needs
    copying for Pillow's TIFF parser; every other segment is skipped by size.
    Keep Qt's metadata handlers out of concurrent Viewer/thumbnail reads.
    """
    with memoryview(data) as payload:
        size = len(payload)
        if size < 4 or payload[:2] != b'\xff\xd8':
            return None
        position = 2
        geometry = None
        orientation = 1
        exif_seen = False
        while position < size:
            if payload[position] != 0xff:
                return None
            while position < size and payload[position] == 0xff:
                position += 1
            if position >= size:
                return None
            marker = payload[position]
            position += 1
            if marker in (0, 0xd8, 0xd9):
                return None
            if marker == 1 or 0xd0 <= marker <= 0xd7:
                continue
            if position + 2 > size:
                return None
            length = (payload[position] << 8) | payload[position + 1]
            end = position + length
            if length < 2 or end > size:
                return None
            if marker == 0xda:
                return (*geometry, orientation in {5, 6, 7, 8}) if geometry else None
            if 0xc0 <= marker <= 0xcf and marker not in (0xc4, 0xc8, 0xcc):
                if length < 8:
                    return None
                height = (payload[position + 3] << 8) | payload[position + 4]
                width = (payload[position + 5] << 8) | payload[position + 6]
                if width <= 0 or height <= 0:
                    return None
                geometry = (width, height)
            elif marker == 0xe1 and not exif_seen and length >= 8 and payload[position + 2:position + 8] == b'Exif\0\0':
                exif_seen = True
                try:
                    exif = Image.Exif()
                    exif.load(bytes(payload[position + 2:end]))
                    orientation = exif.get(274, 1)
                except Exception:
                    orientation = 1
            position = end
        return None


def _read_jpeg_qbytearray_at_most(
    data: QByteArray,
    maximum_size: JpegMaximumSize,
) -> tuple[QImage, tuple[int, int]] | None:
    """Decode seekable Qt bytes with codec setup before parallel pixel work."""
    # Reject a plainly invalid entry before entering Qt's JPEG plugin.  Besides
    # avoiding native work, this prevents a first-ever worker-side malformed
    # JPEG probe from hanging plugin error initialization on Windows/offscreen.
    if data.size() < 3 or not data.startsWith(QByteArray(b"\xff\xd8\xff")):
        return None
    # The pixel reader must not re-enter Qt's metadata path either: it can
    # overlap saved-thumbnail reads just like a standalone geometry probe.
    geometry = _jpeg_buffer_geometry(data)
    if geometry is None:
        return None
    raw_width, raw_height, swaps_axes = geometry
    buffer = QBuffer(data)
    if not buffer.open(QIODevice.OpenModeFlag.ReadOnly):
        return None
    try:
        reader = QImageReader(buffer, b"jpeg")
        logical_size = (
            (raw_height, raw_width)
            if swaps_axes
            else (raw_width, raw_height)
        )
        # Retain the smallest decoder-native tier that is still large enough
        # for the final physical frame.  The Viewer then owns one deliberate
        # exact resample with the configured algorithm; an arbitrary decoder
        # resize here would create a hidden first quality pass.
        logical_target = qt_jpeg_compatible_request_size(
            logical_size,
            maximum_size,
        )
        raw_target = (
            (logical_target[1], logical_target[0])
            if swaps_axes
            else logical_target
        )
        reader.setAutoTransform(True)
        reader.setScaledSize(QSize(*raw_target))
        image = read_qimage(reader)
        if image.isNull():
            return None
        return image, logical_size
    finally:
        buffer.close()


@dataclass(frozen=True)
class FolderListingSnapshot:
    folder: Path
    image_ids: tuple[str, ...]
    selected_image: str
    fingerprints: tuple[tuple[str, int | None, int | None], ...] = ()
    generation: int = 0
    sort_identity: str = "name:ascending"
    selected_index: int | None = None
    filter_identity: str = "browser-visible-items"
    # False is captured local, True captured online-only, None unknown.
    # Admission evidence does not certify current bytes or permit a read.
    image_availability: tuple[tuple[str, bool | None], ...] = ()

    def with_pages(
        self, images: tuple[str, ...], *, stale: set[str] | None = None,
    ) -> FolderListingSnapshot:
        """Keep Browser order, dropping evidence for removed or replaced pages."""
        known = set(images)
        if stale:
            known.difference_update(stale)
        return replace(
            self, image_ids=images,
            selected_index=images.index(self.selected_image) if self.selected_image in images else None,
            fingerprints=tuple(row for row in self.fingerprints if row[0] in known),
            image_availability=tuple(row for row in self.image_availability
                                     if isinstance(row, tuple) and len(row) == 2
                                     and isinstance(row[0], str) and row[0] in known),
        )


@dataclass(frozen=True)
class SevenZipListingSnapshot:
    listing: ArchiveListing
    image_entries: tuple[ArchiveEntry, ...]


@dataclass(frozen=True)
class StreamedJpegDecode:
    qimage: QImage
    original_size: tuple[int, int]
    bytes_read: int
    read_calls: int
    backend: str = "python-sequential-qiodevice"
    full_payload_materializations: int = 0


class _ZipEntrySequentialDevice(QIODevice):
    """Expose one ZipExtFile to Qt without materializing the full payload."""

    def __init__(
        self,
        entry,
        *,
        expected_size: int,
        cancelled: threading.Event,
        maximum_bytes: int,
        read_chunk_bytes: int,
    ) -> None:
        super().__init__()
        self._entry = entry
        self._expected_size = max(0, int(expected_size))
        self._cancelled = cancelled
        self._maximum_bytes = max(0, int(maximum_bytes))
        self._read_chunk_bytes = max(1, int(read_chunk_bytes))
        self.bytes_read = 0
        self.read_calls = 0
        self.too_large = False
        self.read_error: Exception | None = None

    def isSequential(self) -> bool:
        return True

    def bytesAvailable(self) -> int:
        remaining = max(0, self._expected_size - self.bytes_read)
        return remaining + super().bytesAvailable()

    def readData(self, maximum_length: int) -> bytes:
        if (
            maximum_length <= 0
            or self._cancelled.is_set()
            or self.too_large
            or self.read_error is not None
        ):
            return b""
        allowed = self._maximum_bytes - self.bytes_read
        if allowed < 0:
            self.too_large = True
            return b""
        request_size = min(
            int(maximum_length),
            self._read_chunk_bytes,
            allowed + 1,
        )
        if request_size <= 0:
            return b""
        try:
            chunk = self._entry.read(request_size)
            self.read_calls += 1
        except Exception as exc:
            self.read_error = exc
            return b""
        self.bytes_read += len(chunk)
        if self.bytes_read > self._maximum_bytes:
            self.too_large = True
            return b""
        # A request can be cancelled while ZipExtFile.read() is inflating data.
        # Returning EOF lets QImageReader unwind; the caller then raises the
        # repository's existing PROCESS_CANCELLED error.
        if self._cancelled.is_set():
            return b""
        return chunk

    def writeData(self, _data: bytes) -> int:
        return -1


class ImageSourceError(RuntimeError):
    def __init__(self, message: str, *, code: str | None = None) -> None:
        self.code = code
        super().__init__(message)


def _require_image_decoder(image_id: str) -> None:
    message = pillow_plugins.decoder_unavailable_message(image_id)
    if message is not None:
        raise ImageSourceError(message, code="decoder_unavailable")


class ImageSource(ABC):
    load_sizes_lazily = False
    compatible_jpeg_unknown_area_multiplier = 1

    def __init__(self, source_path: str | Path) -> None:
        self.source_path = Path(source_path)
        self.vector_pdfium_service = None

    @abstractmethod
    def list_images(self) -> list[str]:
        raise NotImplementedError

    @abstractmethod
    def open_image(self, image_id: str) -> Image.Image:
        raise NotImplementedError

    @abstractmethod
    def display_path(self, image_id: str) -> str:
        raise NotImplementedError

    def file_size(self, image_id: str) -> int | None:
        return None

    def read_animation_payload(self, image_id: str) -> bytes | None:
        """Return the compressed bytes of an animated image, or None.

        The Viewer keeps this payload and decodes frames lazily (ZipPlaFork's
        ``GifProvider`` keeps the GIF stream the same way).
        """
        return None

    def logical_size(self, image_id: str) -> tuple[int, int] | None:
        return None

    def _vector_payload(self, image_id, cancel_token=None):
        from .vector_image_decoder import read_vector, MAX_INPUT_BYTES, MAX_SVG_BYTES, check_cancel
        suffix = Path(image_id).suffix.casefold()
        if suffix not in IMAGE_EXTENSIONS:
            raise ImageSourceError("Vector loading is disabled")
        limit = MAX_SVG_BYTES if suffix == '.svg' else MAX_INPUT_BYTES
        require_local(self.source_path)
        check_cancel(cancel_token)
        if isinstance(self, FolderImageSource):
            return read_vector(image_id, suffix)
        if isinstance(self, ZipImageSource):
            cancelled = self._begin_request(image_id)
            try:
                with self._lock:
                    info = self._zip.getinfo(image_id)
                    if info.file_size > limit:
                        raise ImageSourceError('Vector entry exceeds limit')
                    with self._zip.open(info) as stream:
                        data = stream.read(limit + 1)
                self._raise_if_cancelled(cancelled)
                check_cancel(cancel_token)
                return read_vector(data, suffix)
            finally:
                self._finish_request(image_id, cancelled)
        if isinstance(self, SevenZipImageSource):
            entry = self._entry_by_id.get(image_id)
            if entry is None or entry.size is None or entry.size > limit:
                raise ImageSourceError('Vector entry exceeds limit')
            data = self._read_payload(image_id)
            check_cancel(cancel_token)
            return read_vector(data, suffix)
        raise ImageSourceError('Vector source unavailable')

    def render_vector(self, image_id, bounds=None, *, probe=False, cancel_token=None):
        from .vector_image_decoder import render_vector
        return render_vector(self._vector_payload(image_id, cancel_token),
                             Path(image_id).suffix.casefold(), bounds, probe=probe,
                             service=self.vector_pdfium_service, cancel_token=cancel_token)

    def _open_vector_image(self, image_id, bounds=None):
        from .vector_image_decoder import vector_pil
        return vector_pil(self._vector_payload(image_id), Path(image_id).suffix.casefold(), bounds,
                          service=self.vector_pdfium_service)

    def page_identity(self, image_id: str) -> str:
        return str(image_id)

    def index_for_identity(self, identity: str) -> int:
        target = str(identity)
        for index, image_id in enumerate(self.list_images()):
            if self.page_identity(image_id) == target:
                return index
        return -1

    def path_for_index(self, index: int) -> str | None:
        images = self.list_images()
        if 0 <= int(index) < len(images):
            return images[int(index)]
        return None

    def open_qimage(self, image_id: str) -> QImage | None:
        return None

    def open_static_webp_qimage(self, image_id: str) -> QImage | None:
        """Optional worker decoder for a static, untransformed WebP raster."""
        return None

    def open_qimage_at_most(
        self,
        image_id: str,
        maximum_size: JpegMaximumSize,
    ) -> tuple[QImage, tuple[int, int]] | None:
        return None

    def open_compatible_jpeg_at_most(
        self,
        image_id: str,
        maximum_size: JpegMaximumSize,
    ) -> StreamedJpegDecode | None:
        return None

    def estimate_compatible_jpeg_size(
        self,
        logical_size: tuple[int, int],
        maximum_size: JpegMaximumSize,
    ) -> tuple[int, int]:
        """Return the retained decoded size used for cache admission.

        The default matches QImageReader's exact scaled output.  Backends that
        retain a coarser native decoder tier override this without exposing
        backend checks to the shared RasterBookRuntime.
        """

        return jpeg_decode_target_size(logical_size, maximum_size)

    def probe_jpeg_size(self, image_id: str) -> tuple[int, int] | None:
        """Read JPEG header dimensions without decoding pixel storage.

        RasterBookRuntime calls this only from a prefetch worker when retained
        pixel cost cannot be bounded from the lazy page index.  Keeping the
        probe behind the source API preserves archive locking/cancellation and
        prevents PageModel or the GUI thread from becoming an eager metadata
        reader.
        """

        if Path(image_id).suffix.casefold() not in {".jpg", ".jpeg", ".jpe"}:
            return None
        return self.probe_image_size(image_id)

    def probe_image_size(self, image_id: str) -> tuple[int, int] | None:
        """Read logical header dimensions without decoding pixel storage."""

        return self.logical_size(image_id)

    def probe_image_is_animated(self, image_id: str) -> bool | None:
        """Return animation state when the source can inspect its header cheaply.

        ``None`` means that the source cannot establish a safe answer without
        decoding.  Callers must treat that value as animated for retained
        memory estimates.
        """

        del image_id
        return None

    def fork_for_thumbnail(self) -> ImageSource:
        """Return a source session suitable for PageList thumbnail work.

        The default keeps compatibility with lightweight/custom sources.  A
        caller owns the returned source only when it is not ``self``.
        """
        return self

    def close(self) -> None:
        pass


class FolderImageSource(ImageSource):
    load_sizes_lazily = True
    # Pillow/libjpeg may retain a native tier just under twice the requested
    # width and height when the original dimensions are not indexed yet.
    compatible_jpeg_unknown_area_multiplier = 4

    def __init__(
        self,
        folder_path: str | Path,
        *,
        recursive: bool = False,
        sort_descending: bool = False,
        use_zippla_cover: bool = False,
        image_snapshot: tuple[str, ...] | None = None,
        file_size_snapshot: tuple[tuple[str, int | None], ...] | None = None,
        listing_snapshot: FolderListingSnapshot | None = None,
        _admitted_image_snapshot: tuple[str, ...] | None = None,
    ) -> None:
        super().__init__(folder_path)
        require_local(folder_path)
        self.recursive = recursive
        self.sort_descending = sort_descending
        self.use_zippla_cover = bool(use_zippla_cover)
        # Only a thumbnail fork supplies this internal, already admitted list.
        # Rechecking it could remove pages and desynchronize thumbnail indices.
        self._image_snapshot = _admitted_image_snapshot
        if self._image_snapshot is None and image_snapshot is not None:
            known_local = self._known_local_snapshot_paths(image_snapshot, listing_snapshot)
            self._image_snapshot = tuple(
                path for path in image_snapshot
                if (self._path_identity(path) in known_local or local_image_candidate(path))
                and not is_cover_artifact_name(
                    Path(path).name, use_zippla_cover=self.use_zippla_cover,
                )
            )
        # Browser order is a book topology snapshot, not merely an open-time
        # directory-listing optimization.  Retain its identity for the whole
        # source lifetime so a plain Viewer reload can preserve the same page
        # order instead of silently falling back to natural filename order.
        self.listing_snapshot = (
            listing_snapshot if self._image_snapshot is not None else None
        )
        self.recycle_roots: frozenset[str] = frozenset()
        self.missing_recycle_pages: frozenset[str] = frozenset()
        self.recycle_order_snapshot: FolderListingSnapshot | None = None
        self._listed_images: tuple[str, ...] | None = self._image_snapshot
        self._identity_indexes: dict[str, int] | None = (
            self._build_identity_indexes(self._image_snapshot)
            if self._image_snapshot is not None else None
        )
        self._metadata_lock = threading.Lock()
        self._size_cache: dict[str, tuple[int, int]] = {}
        self._animation_cache: dict[str, bool | None] = {}
        self._file_size_cache = {
            self._path_identity(image_id): max(0, int(file_size))
            for image_id, file_size in (file_size_snapshot or ())
            if file_size is not None
        }
        if not self.source_path.is_dir():
            raise ImageSourceError(tr('フォルダが見つかりません: {p0}', p0=self.source_path))

    def relevant_recycle_roots(self, roots: frozenset[str]) -> frozenset[str]:
        if not roots:
            return roots
        prefix = self._path_identity(self.source_path).rstrip(os.sep) + os.sep
        return frozenset(root for root in roots if root.startswith(prefix))

    def prepare_recycle_listing(
        self, roots: frozenset[str], recheck: frozenset[str],
    ) -> tuple[str, ...]:
        """Filter once before publishing this source to any page or thumbnail worker."""
        self.recycle_roots = self.relevant_recycle_roots(roots)
        images = tuple(self.list_images())
        recheck = self.relevant_recycle_roots(recheck) - self.recycle_roots
        snapshot = self.listing_snapshot
        # A fresh directory walk already excludes held paths and reflects
        # current existence. Only a precomputed snapshot needs refiltering.
        if self._image_snapshot is None or not (self.recycle_roots or recheck):
            return images
        # Browser availability evidence predates the operation. Check released
        # entries on the open worker, including partial failures and cancellation.
        if recheck:
            stale = set()

            def retained(path: str) -> bool:
                if not RecyclePathHolds.matches(path, recheck):
                    return True
                stale.add(path)
                self._file_size_cache.pop(self._path_identity(path), None)
                return local_image_candidate(path) and os.path.isfile(path)

            images = tuple(path for path in images if retained(path))
            if snapshot is not None:
                self.missing_recycle_pages = frozenset(
                    path for path in snapshot.image_ids if RecyclePathHolds.matches(path, recheck)
                ).difference(images)
                snapshot = snapshot.with_pages(images, stale=stale)
        if self.recycle_roots:
            self.recycle_order_snapshot = snapshot
            images = tuple(path for path in images if not RecyclePathHolds.matches(path, self.recycle_roots))
            if snapshot is not None:
                snapshot = snapshot.with_pages(images)
        self._listed_images = images
        self._identity_indexes = self._build_identity_indexes(images)
        self._image_snapshot = images
        self.listing_snapshot = snapshot
        return images

    def _known_local_snapshot_paths(
        self,
        images: tuple[str, ...] | None,
        snapshot: FolderListingSnapshot | None,
    ) -> set[str]:
        """Build lexical admission evidence once; never authorize payload reads."""
        if self.recursive or snapshot is None or images is None:
            return set()
        try:
            if (snapshot.image_ids != images
                    or self._path_identity(snapshot.folder) != self._path_identity(self.source_path)):
                return set()
            states: dict[str, bool | None] = {}
            for evidence in getattr(snapshot, "image_availability", ()):
                if not isinstance(evidence, tuple) or len(evidence) != 2:
                    return set()
                image_id, online_only = evidence
                if not isinstance(image_id, str):
                    return set()
                state = online_only if type(online_only) is bool else None
                key = self._path_identity(image_id)
                if key in states and states[key] is not state:
                    states[key] = None
                else:
                    states.setdefault(key, state)
        except (TypeError, ValueError):
            return set()
        return {key for key, state in states.items() if state is False}

    def _remember_folder_metadata(
        self,
        image_id: str,
        *,
        byte_count: int | None = None,
        size: tuple[int, int] | None = None,
    ) -> None:
        # Protect only short cache writes; file IO and decoding stay parallel.
        with self._metadata_lock:
            if byte_count is not None:
                self._file_size_cache[self._path_identity(image_id)] = byte_count
            if size is not None:
                self._size_cache[image_id] = size

    def list_images(self) -> list[str]:
        if self._listed_images is not None:
            return list(self._listed_images)
        try:
            if self.recursive:
                def excluded(path: str) -> bool:
                    return self._path_identity(path) in self.recycle_roots

                files = [
                    path
                    for path in walk_local_files(
                        self.source_path, exclude=excluded if self.recycle_roots else None,
                    )
                    if (
                        path.is_file()
                        and path.suffix.lower() in SUPPORTED_EXTENSIONS
                        and not is_cover_artifact_name(
                            path.name, use_zippla_cover=self.use_zippla_cover,
                        )
                    )
                ]
            else:
                files = []
                require_local(self.source_path)
                with os.scandir(self.source_path) as entries:
                    for entry in entries:
                        if self.recycle_roots and self._path_identity(entry.path) in self.recycle_roots:
                            continue
                        if (
                            os.path.splitext(entry.name)[1].lower()
                            not in SUPPORTED_EXTENSIONS
                            or is_cover_artifact_name(
                                entry.name, use_zippla_cover=self.use_zippla_cover,
                            )
                        ):
                            continue
                        try:
                            is_file = local_image_candidate(entry.path) and entry.is_file(follow_symlinks=True)
                        except OSError:
                            # Match Path.is_file(): an entry removed during
                            # enumeration, or otherwise unavailable, is simply
                            # no longer part of the book.
                            continue
                        if is_file:
                            files.append(Path(entry.path))
        except OSError as exc:
            raise ImageSourceError(tr('フォルダを読み込めません: {p0}', p0=self.source_path)) from exc

        listed = tuple(
            str(path)
            for path in natsorted(
                files,
                key=lambda item: str(item.relative_to(self.source_path)),
                reverse=self.sort_descending,
            )
        )
        # Publish both immutable listing and its index together. Book opening
        # builds this on the worker; page navigation never walks all paths.
        self._identity_indexes = self._build_identity_indexes(listed)
        self._listed_images = listed
        return list(listed)

    @staticmethod
    def _path_identity(path: str | Path) -> str:
        return os.path.normcase(
            os.path.abspath(os.path.normpath(os.fspath(path)))
        ).casefold()

    def page_identity(self, image_id: str) -> str:
        return self._path_identity(image_id)

    def index_for_identity(self, identity: str) -> int:
        if self._identity_indexes is None:
            self.list_images()
        return self._identity_indexes.get(self._path_identity(identity), -1)

    @classmethod
    def _build_identity_indexes(cls, images: tuple[str, ...]) -> dict[str, int]:
        indexes: dict[str, int] = {}
        for index, image_id in enumerate(images):
            indexes.setdefault(cls._path_identity(image_id), index)
        return indexes

    def index_for_path(self, path: str | Path) -> int:
        return self.index_for_identity(os.fspath(path))

    def read_animation_payload(self, image_id: str) -> bytes | None:
        return _folder_read_animation_payload(image_id)

    def open_image(self, image_id: str) -> Image.Image:
        if Path(image_id).suffix.casefold() in {'.svg', '.ai'}:
            return self._open_vector_image(image_id)
        try:
            require_local(image_id)
            if Path(image_id).suffix.casefold() in PSD_EXTENSIONS:
                data = _read_image_file_bytes(image_id)
                result = decode_psd_image(data)
                setattr(result, "_nivis_source_is_animated", False)
                self._remember_folder_metadata(
                    image_id,
                    byte_count=len(data),
                    size=result.size,
                )
                with self._metadata_lock:
                    self._animation_cache[image_id] = False
                return result

            suffix = Path(image_id).suffix.casefold()
            if suffix in CREATIVE_PROJECT_EXTENSIONS:
                result = decode_creative_image(
                    image_id,
                    suffix=suffix,
                )
                setattr(result, "_nivis_source_is_animated", False)
                try:
                    byte_count = Path(image_id).stat().st_size
                except OSError:
                    byte_count = None
                self._remember_folder_metadata(
                    image_id,
                    byte_count=byte_count,
                    size=result.size,
                )
                with self._metadata_lock:
                    self._animation_cache[image_id] = False
                return result

            # Detach the decoder from the filesystem before Pillow performs
            # potentially expensive pixel decoding.  On Windows this avoids
            # holding the source file open while a queued Viewer task runs.
            _require_image_decoder(image_id)
            data = _read_image_file_bytes(image_id)
            self._remember_folder_metadata(image_id, byte_count=len(data))
            with (
                io.BytesIO(data) as stream,
                Image.open(stream, formats=_pillow_formats_for_image(image_id, data)) as image,
            ):
                image.seek(0)
                source_is_animated = bool(
                    getattr(image, "is_animated", False)
                    or int(getattr(image, "n_frames", 1)) != 1
                )
                result = _orient_first_frame(image, animated=source_is_animated)
                result.load()
                setattr(result, "_nivis_source_is_animated", source_is_animated)
                self._remember_folder_metadata(image_id, size=result.size)
                with self._metadata_lock:
                    self._animation_cache[image_id] = source_is_animated
                return result
        except ImageSourceError:
            raise
        except Exception as exc:
            raise ImageSourceError(tr('画像を読み込めません: {p0}', p0=image_id)) from exc

    def open_qimage(self, image_id: str) -> QImage | None:
        if Path(image_id).suffix.casefold() != ".webp":
            return None
        try:
            data = _read_image_file_bytes(image_id)
        except OSError:
            return None
        self._remember_folder_metadata(image_id, byte_count=len(data))
        image = _read_webp_qimage(data)
        if image is None:
            return None
        self._remember_folder_metadata(image_id, size=(image.width(), image.height()))
        return image

    def open_static_webp_qimage(self, image_id: str) -> QImage | None:
        if (
            Path(image_id).suffix.casefold() != ".webp"
            or self.probe_image_is_animated(image_id) is not False
        ):
            return None
        cancelled = source_request_token()
        if cancelled.is_set():
            return None
        try:
            data = _read_image_file_bytes(image_id)
        except OSError:
            return None
        self._remember_folder_metadata(image_id, byte_count=len(data))
        if cancelled.is_set():
            return None
        image = _read_static_webp_qimage(data)
        if cancelled.is_set() or image is None:
            return None
        self._remember_folder_metadata(image_id, size=(image.width(), image.height()))
        return image

    def open_qimage_at_most(
        self,
        image_id: str,
        maximum_size: JpegMaximumSize,
    ) -> tuple[QImage, tuple[int, int]] | None:
        if Path(image_id).suffix.casefold() not in {".jpg", ".jpeg", ".jpe"}:
            return None
        try:
            data = _read_image_file_bytes(image_id)
        except OSError:
            return None
        self._remember_folder_metadata(image_id, byte_count=len(data))
        decoded = _read_folder_jpeg_qimage_at_most(data, maximum_size)
        if decoded is not None:
            _image, logical_size = decoded
            self._remember_folder_metadata(image_id, size=logical_size)
        return decoded

    def open_compatible_jpeg_at_most(
        self,
        image_id: str,
        maximum_size: JpegMaximumSize,
    ) -> StreamedJpegDecode | None:
        if Path(image_id).suffix.casefold() not in {".jpg", ".jpeg", ".jpe"}:
            return None
        try:
            data = _read_image_file_bytes(image_id)
        except OSError:
            return None
        self._remember_folder_metadata(image_id, byte_count=len(data))
        decoded = _read_folder_compatible_jpeg_at_most(data, maximum_size)
        if decoded is None:
            return None
        image, logical_size = decoded
        self._remember_folder_metadata(image_id, size=logical_size)
        return StreamedJpegDecode(
            qimage=image,
            original_size=logical_size,
            bytes_read=len(data),
            read_calls=1,
            backend="pillow-jpeg-draft",
            full_payload_materializations=1,
        )

    def estimate_compatible_jpeg_size(
        self,
        logical_size: tuple[int, int],
        maximum_size: JpegMaximumSize,
    ) -> tuple[int, int]:
        return jpeg_native_reduction_size(logical_size, maximum_size)

    def logical_size(self, image_id: str) -> tuple[int, int] | None:
        if Path(image_id).suffix.casefold() in {'.svg', '.ai'}:
            return self.render_vector(image_id, probe=True)
        with self._metadata_lock:
            cached = self._size_cache.get(image_id)
        if cached is not None:
            return cached

        require_local(image_id)

        if Path(image_id).suffix.casefold() in PSD_EXTENSIONS:
            try:
                header = _read_image_file_bytes(
                    image_id,
                    maximum_bytes=PSD_HEADER_SIZE,
                )
            except OSError:
                return None
            logical = probe_psd_size_from_header(header)
            if logical is not None:
                self._remember_folder_metadata(image_id, size=logical)
            return logical

        suffix = Path(image_id).suffix.casefold()
        if suffix in CREATIVE_PROJECT_EXTENSIONS:
            logical = probe_creative_image_size(
                image_id,
                suffix=suffix,
            )
            if logical is not None:
                self._remember_folder_metadata(image_id, size=logical)
            return logical

        try:
            with Image.open(
                image_id,
                formats=("WEBP",) if suffix == ".webp" else None,
            ) as image:
                width, height = image.size
                orientation = image.getexif().get(274, 1)
                if orientation in {5, 6, 7, 8}:
                    width, height = height, width
                logical = (width, height)
                self._remember_folder_metadata(image_id, size=logical)
                return logical
        except Exception:
            return None

    def probe_image_is_animated(self, image_id: str) -> bool | None:
        if Path(image_id).suffix.casefold() in {'.svg', '.ai'}:
            return False
        with self._metadata_lock:
            if image_id in self._animation_cache:
                return self._animation_cache[image_id]

        if Path(image_id).suffix.casefold() in PSD_EXTENSIONS:
            with self._metadata_lock:
                self._animation_cache[image_id] = False
            return False

        if Path(image_id).suffix.casefold() in CREATIVE_PROJECT_EXTENSIONS:
            with self._metadata_lock:
                self._animation_cache[image_id] = False
            return False

        try:
            suffix = Path(image_id).suffix.casefold()
            data = _read_image_file_bytes(
                image_id,
                maximum_bytes=_ANIMATION_PROBE_BYTES,
            )
            result = _probe_animation_from_header(data, suffix)
            if result is None:
                return None
            with self._metadata_lock:
                self._animation_cache[image_id] = result
            return result
        except Exception:
            return None

    def probe_image_size(self, image_id: str) -> tuple[int, int] | None:
        """Read folder image geometry without decoding pixels.

        Header probes stay outside Qt image handlers so saved-thumbnail and
        Viewer pixel decoders can run concurrently. Explicit Pillow formats
        avoid generic plugin discovery for malformed input.
        """

        if Path(image_id).suffix.casefold() in {'.svg', '.ai'}:
            return self.render_vector(image_id, probe=True)

        with self._metadata_lock:
            cached = self._size_cache.get(image_id)
        if cached is not None:
            return cached
        suffix = Path(image_id).suffix.casefold()
        if suffix in PSD_EXTENSIONS:
            return self.logical_size(image_id)
        if suffix in CREATIVE_PROJECT_EXTENSIONS:
            return self.logical_size(image_id)
        if suffix in {".avif", ".jxl", ".webp"}:
            return self.logical_size(image_id)
        require_local(image_id)
        try:
            with open(image_id, 'rb') as stream:
                logical_size = _probe_raster_header_size(stream, image_id)
        except Exception:
            return None
        if logical_size is not None:
            self._remember_folder_metadata(image_id, size=logical_size)
        return logical_size

    def display_path(self, image_id: str) -> str:
        return str(Path(image_id))

    def file_size(self, image_id: str) -> int | None:
        with self._metadata_lock:
            return self._file_size_cache.get(self._path_identity(image_id))

    def fork_for_thumbnail(self) -> ImageSource:
        source = FolderImageSource(
            self.source_path,
            recursive=self.recursive,
            sort_descending=self.sort_descending,
            use_zippla_cover=self.use_zippla_cover,
            _admitted_image_snapshot=tuple(self.list_images()),
            listing_snapshot=self.listing_snapshot,
        )
        source.vector_pdfium_service = self.vector_pdfium_service
        return source


def _folder_read_animation_payload(image_id: str) -> bytes | None:
    try:
        return _read_image_file_bytes(image_id)
    except OSError:
        return None


class ZipImageSource(ImageSource):
    supports_scoped_cancellation = True
    load_sizes_lazily = True
    _READ_CHUNK_BYTES = 1024 * 1024

    def __init__(self, archive_path: str | Path, *, sort_descending: bool = False) -> None:
        super().__init__(archive_path)
        require_local(archive_path)
        self.sort_descending = sort_descending
        if not self.source_path.is_file():
            raise ImageSourceError(tr('書庫が見つかりません: {p0}', p0=self.source_path))

        try:
            self._zip = zipfile.ZipFile(self.source_path, "r")
        except zipfile.BadZipFile as exc:
            raise ImageSourceError(tr('ZIP/CBZとして開けません: {p0}', p0=self.source_path)) from exc
        except OSError as exc:
            raise ImageSourceError(tr('書庫を開けません: {p0}', p0=self.source_path)) from exc
        self._lock = threading.RLock()
        self._active_lock = threading.RLock()
        self._closed = threading.Event()
        self._zip_closed = False
        self._active_requests: dict[str, set[threading.Event]] = {}
        self._read_ahead = None
        self._listed_images: tuple[str, ...] | None = None
        self._display_names: dict[str, str] = {}
        self._size_cache: dict[str, tuple[int, int]] = {}
        self._animation_cache: dict[str, bool | None] = {}

    def list_images(self) -> list[str]:
        if self._listed_images is not None:
            return list(self._listed_images)
        names = []
        for info in self._zip.infolist():
            if info.is_dir() or Path(info.filename).suffix.lower() not in SUPPORTED_EXTENSIONS:
                continue
            names.append(info.filename)
            self._display_names[info.filename] = self._decode_display_name(info)
        self._listed_images = tuple(
            natsorted(
                names,
                key=lambda name: self._display_names.get(name, name),
                reverse=self.sort_descending,
            )
        )
        return list(self._listed_images)

    def read_animation_payload(self, image_id: str) -> bytes | None:
        cancelled = self._begin_request(image_id)
        stream = None
        try:
            stream = self._read_entry_stream(image_id, cancelled)
            self._raise_if_cancelled(cancelled)
            return stream.getvalue()
        except Exception:
            return None
        finally:
            if stream is not None:
                stream.close()
            self._finish_request(image_id, cancelled)

    def open_image(self, image_id: str) -> Image.Image:
        if Path(image_id).suffix.casefold() in {'.svg', '.ai'}:
            return self._open_vector_image(image_id)
        _require_image_decoder(image_id)
        cancelled = self._begin_request(image_id)
        stream = None
        try:
            stream = self._read_entry_stream(image_id, cancelled)
            self._raise_if_cancelled(cancelled)

            if Path(image_id).suffix.casefold() in PSD_EXTENSIONS:
                result = decode_psd_image(stream.getvalue())
                source_is_animated = False
                setattr(result, "_nivis_source_is_animated", False)
            elif Path(image_id).suffix.casefold() in CREATIVE_PROJECT_EXTENSIONS:
                result = decode_creative_image(
                    stream.getvalue(),
                    suffix=Path(image_id).suffix.casefold(),
                )
                source_is_animated = False
                setattr(result, "_nivis_source_is_animated", False)
            else:
                with Image.open(stream) as image:
                    image.seek(0)
                    source_is_animated = bool(
                        getattr(image, "is_animated", False)
                        or int(getattr(image, "n_frames", 1)) != 1
                    )
                    result = _orient_first_frame(image, animated=source_is_animated)
                    result.load()
                    setattr(
                        result,
                        "_nivis_source_is_animated",
                        source_is_animated,
                    )

            with self._lock:
                self._animation_cache[image_id] = source_is_animated
            if cancelled.is_set():
                result.close()
                self._raise_if_cancelled(cancelled)
            return result
        except ImageSourceError:
            raise
        except Exception as exc:
            raise ImageSourceError(tr('書庫内の画像を読み込めません: {p0}', p0=image_id)) from exc
        finally:
            if stream is not None:
                stream.close()
            self._finish_request(image_id, cancelled)

    def open_qimage(self, image_id: str) -> QImage | None:
        if Path(image_id).suffix.casefold() != ".webp":
            return None
        cancelled = self._begin_request(image_id)
        try:
            stream = self._read_entry_stream(image_id, cancelled)
            self._raise_if_cancelled(cancelled)
            image = _read_webp_qimage(stream.getvalue())
            self._raise_if_cancelled(cancelled)
            return image
        except ImageSourceError:
            raise
        except Exception:
            return None
        finally:
            self._finish_request(image_id, cancelled)

    def open_static_webp_qimage(self, image_id: str) -> QImage | None:
        if (
            Path(image_id).suffix.casefold() != ".webp"
            or self.probe_image_is_animated(image_id) is not False
        ):
            return None
        cancelled = self._begin_request(image_id)
        try:
            stream = self._read_entry_stream(image_id, cancelled)
            self._raise_if_cancelled(cancelled)
            image = _read_static_webp_qimage(stream.getvalue())
            self._raise_if_cancelled(cancelled)
            return image
        except ImageSourceError:
            raise
        except Exception:
            return None
        finally:
            self._finish_request(image_id, cancelled)

    def open_qimage_at_most(
        self,
        image_id: str,
        maximum_size: JpegMaximumSize,
    ) -> tuple[QImage, tuple[int, int]] | None:
        if Path(image_id).suffix.casefold() not in {".jpg", ".jpeg", ".jpe"}:
            return None
        cancelled = self._begin_request(image_id)
        try:
            stream = self._read_entry_stream(image_id, cancelled)
            self._raise_if_cancelled(cancelled)
            decoded = _read_jpeg_qimage_at_most(
                stream.getvalue(),
                maximum_size,
            )
            self._raise_if_cancelled(cancelled)
            return decoded
        except ImageSourceError:
            raise
        except Exception:
            return None
        finally:
            self._finish_request(image_id, cancelled)

    def open_streamed_jpeg_at_most(
        self,
        image_id: str,
        maximum_size: JpegMaximumSize,
    ) -> StreamedJpegDecode | None:
        """Decode a ZIP JPEG directly from ZipExtFile through QImageReader."""
        if Path(image_id).suffix.casefold() not in {".jpg", ".jpeg", ".jpe"}:
            return None
        cancelled = self._begin_request(image_id)
        try:
            self._raise_if_cancelled(cancelled)
            with self._lock:
                self._raise_if_cancelled(cancelled)
                info = self._zip.NameToInfo.get(image_id)
                if info is None:
                    raise ImageSourceError(
                        tr('書庫内の画像が見つかりません: {p0}', p0=image_id),
                        code=ArchiveErrorCode.ENTRY_NOT_FOUND.value,
                    )
                if info.file_size > MAX_IMAGE_ENTRY_BYTES:
                    raise ImageSourceError(
                        tr('書庫内の画像が大きすぎます。'),
                        code=ArchiveErrorCode.ENTRY_TOO_LARGE.value,
                    )
                self._raise_if_cancelled(cancelled)
                try:
                    entry = self._zip.open(info, "r")
                except ImageSourceError:
                    raise
                except Exception:
                    return None
                with entry:
                    device = _ZipEntrySequentialDevice(
                        entry,
                        expected_size=info.file_size,
                        cancelled=cancelled,
                        maximum_bytes=MAX_IMAGE_ENTRY_BYTES,
                        read_chunk_bytes=self._READ_CHUNK_BYTES,
                    )
                    if not device.open(QIODevice.OpenModeFlag.ReadOnly):
                        return None
                    try:
                        reader = QImageReader(device, b"jpeg")
                        raw_size = reader.size()
                        transformation = reader.transformation()
                        self._raise_if_cancelled(cancelled)
                        if device.too_large:
                            raise ImageSourceError(
                                tr('書庫内の画像が大きすぎます。'),
                                code=ArchiveErrorCode.ENTRY_TOO_LARGE.value,
                            )
                        if device.read_error is not None:
                            return None
                        raw_width = raw_size.width()
                        raw_height = raw_size.height()
                        if raw_width <= 0 or raw_height <= 0:
                            return None

                        swaps_axes = bool(
                            transformation
                            & QImageIOHandler.Transformation.TransformationRotate90
                        )
                        logical_size = (
                            (raw_height, raw_width)
                            if swaps_axes
                            else (raw_width, raw_height)
                        )
                        logical_target = jpeg_decode_target_size(
                            logical_size,
                            maximum_size,
                        )
                        raw_target = (
                            (logical_target[1], logical_target[0])
                            if swaps_axes
                            else logical_target
                        )

                        reader.setAutoTransform(True)
                        reader.setScaledSize(QSize(*raw_target))
                        image = read_qimage(reader)
                        self._raise_if_cancelled(cancelled)
                        if device.too_large:
                            raise ImageSourceError(
                                tr('書庫内の画像が大きすぎます。'),
                                code=ArchiveErrorCode.ENTRY_TOO_LARGE.value,
                            )
                        if device.read_error is not None or image.isNull():
                            return None
                        return StreamedJpegDecode(
                            qimage=image,
                            original_size=logical_size,
                            bytes_read=device.bytes_read,
                            read_calls=device.read_calls,
                        )
                    finally:
                        device.close()
        except ImageSourceError:
            raise
        except Exception:
            return None
        finally:
            self._finish_request(image_id, cancelled)

    def open_compatible_jpeg_at_most(
        self,
        image_id: str,
        maximum_size: JpegMaximumSize,
    ) -> StreamedJpegDecode | None:
        """Decode through one seekable QByteArray owned by the page job.

        A Python ``QIODevice.readData`` callback for every libjpeg request is
        measurably slower on large detailed JPEGs.  Reading the entry in large
        chunks directly into one reserved ``QByteArray`` keeps one payload
        materialization, then lets QBuffer/QImageReader stay in C++.
        """
        if Path(image_id).suffix.casefold() not in {".jpg", ".jpeg", ".jpe"}:
            return None
        cancelled = self._begin_request(image_id)
        try:
            ahead = self._read_ahead
            payload, read_calls = (
                ahead.read_foreground(image_id, cancelled, self._read_entry_qbytearray)
                if ahead is not None
                else self._read_entry_qbytearray(image_id, cancelled)
            )
            self._raise_if_cancelled(cancelled)
            if ahead is not None:
                ahead.kick(image_id)
            if payload.size() < 3 or not payload.startsWith(
                QByteArray(b"\xff\xd8\xff")
            ):
                # A declared JPEG with no JPEG signature is terminal input,
                # not a reason to reopen/materialize the same ZIP entry through
                # every fallback decoder.  Failing here also keeps first-use
                # plugin initialization away from a malformed worker payload.
                raise ImageSourceError(
                    tr('書庫内のJPEGが破損しています: {p0}', p0=image_id)
                )
            decoded = _read_jpeg_qbytearray_at_most(
                payload,
                maximum_size,
            )
            self._raise_if_cancelled(cancelled)
            if decoded is None:
                return None
            image, logical_size = decoded
            self._size_cache[image_id] = logical_size
            return StreamedJpegDecode(
                qimage=image,
                original_size=logical_size,
                bytes_read=payload.size(),
                read_calls=read_calls,
                backend="qbytearray-qbuffer",
                full_payload_materializations=1,
            )
        except ImageSourceError:
            raise
        except Exception:
            return None
        finally:
            self._finish_request(image_id, cancelled)

    def estimate_compatible_jpeg_size(
        self,
        logical_size: tuple[int, int],
        maximum_size: JpegMaximumSize,
    ) -> tuple[int, int]:
        return qt_jpeg_compatible_request_size(logical_size, maximum_size)

    def probe_image_size(self, image_id: str) -> tuple[int, int] | None:
        """Probe a bounded header through a native buffer, never a Python device.

        Qt plugin discovery may call readData while holding native locks.
        A Python QIODevice callback can then wait for the GIL while another
        reader waits in Qt. Keep ZIP I/O and Python callbacks outside Qt.
        Unusually large headers fall back to geometry from the actual decode.
        """

        if Path(image_id).suffix.casefold() in {'.svg', '.ai'}:
            return self.render_vector(image_id, probe=True)

        cached = self._size_cache.get(image_id)
        if cached is not None:
            return cached

        if Path(image_id).suffix.casefold() in PSD_EXTENSIONS:
            cancelled = self._begin_request(image_id)
            try:
                self._raise_if_cancelled(cancelled)
                with self._lock:
                    try:
                        info = self._zip.getinfo(image_id)
                    except KeyError as exc:
                        raise ImageSourceError(
                            tr(
                                '書庫内の画像が見つかりません: {p0}',
                                p0=image_id,
                            ),
                            code=ArchiveErrorCode.ENTRY_NOT_FOUND.value,
                        ) from exc
                    if info.file_size > MAX_IMAGE_ENTRY_BYTES:
                        raise ImageSourceError(
                            tr('書庫内の画像が大きすぎます。'),
                            code=ArchiveErrorCode.ENTRY_TOO_LARGE.value,
                        )
                    with self._zip.open(info, "r") as entry:
                        header = entry.read(PSD_HEADER_SIZE)

                self._raise_if_cancelled(cancelled)
                logical = probe_psd_size_from_header(header)
                if logical is not None:
                    self._size_cache[image_id] = logical
                return logical
            finally:
                self._finish_request(image_id, cancelled)

        suffix = Path(image_id).suffix.casefold()
        if suffix in CREATIVE_PROJECT_EXTENSIONS:
            # Nested KRA/ORA/CLIP probes would require seeking through the
            # whole outer compressed entry. Avoid eager geometry work there;
            # the real decode will publish its dimensions. XCF has a fixed
            # small header, so it remains cheap to probe.
            if suffix not in XCF_EXTENSIONS:
                return None
            cancelled = self._begin_request(image_id)
            try:
                self._raise_if_cancelled(cancelled)
                with self._lock:
                    info = self._zip.NameToInfo.get(image_id)
                    if info is None:
                        raise ImageSourceError(
                            tr('書庫内の画像が見つかりません: {p0}', p0=image_id),
                            code=ArchiveErrorCode.ENTRY_NOT_FOUND.value,
                        )
                    if info.file_size > MAX_IMAGE_ENTRY_BYTES:
                        raise ImageSourceError(
                            tr('書庫内の画像が大きすぎます。'),
                            code=ArchiveErrorCode.ENTRY_TOO_LARGE.value,
                        )
                    with self._zip.open(info, "r") as entry:
                        header = entry.read(XCF_HEADER_READ_BYTES)
                self._raise_if_cancelled(cancelled)
                logical = probe_xcf_size_from_header(header)
                if logical is not None:
                    self._size_cache[image_id] = logical
                return logical
            finally:
                self._finish_request(image_id, cancelled)

        cancelled = self._begin_request(image_id)
        try:
            self._raise_if_cancelled(cancelled)
            with self._lock:
                self._raise_if_cancelled(cancelled)
                info = self._zip.NameToInfo.get(image_id)
                if info is None:
                    raise ImageSourceError(
                        tr('書庫内の画像が見つかりません: {p0}', p0=image_id),
                        code=ArchiveErrorCode.ENTRY_NOT_FOUND.value,
                    )
                if info.file_size > MAX_IMAGE_ENTRY_BYTES:
                    raise ImageSourceError(
                        tr('書庫内の画像が大きすぎます。'),
                        code=ArchiveErrorCode.ENTRY_TOO_LARGE.value,
                    )
                entry = self._zip.open(info, "r")
            with entry:
                header = bytearray()
                for limit in (64 * 1024, 256 * 1024, 1024 * 1024):
                    self._raise_if_cancelled(cancelled)
                    with self._lock:
                        chunk = entry.read(max(0, min(limit, info.file_size) - len(header)))
                    header.extend(chunk)
                    self._raise_if_cancelled(cancelled)
                    if suffix == ".webp" or (
                        header.startswith(b"RIFF") and header[8:12] == b"WEBP"
                    ):
                        # WebP metadata must not enter QImageReader.size while
                        # parallel jobs decode WebP pixels. The folder adapter
                        # already avoids that path; ZIP must do so as well.
                        # Keep the bounded ZIP read: EXIF beyond this budget is
                        # resolved by the eventual decode, not a full-entry probe.
                        logical = probe_webp_size(bytes(header), file_size=info.file_size)
                        if logical is not None:
                            self._size_cache[image_id] = logical
                            return logical
                        if len(header) >= info.file_size or not chunk:
                            return None
                        continue
                    # Never overlap Qt metadata probing with Qt pixel reads.
                    # Keep bounded header parsing outside the ZIP source lock.
                    try:
                        if header.startswith(b'\xff\xd8\xff'):
                            geometry = _jpeg_buffer_geometry(header)
                            if geometry is None:
                                logical_size = None
                            else:
                                width, height, swaps_axes = geometry
                                logical_size = (height, width) if swaps_axes else (width, height)
                        else:
                            with io.BytesIO(header) as stream:
                                logical_size = _probe_raster_header_size(stream, image_id)
                    except Exception:
                        logical_size = None
                    self._raise_if_cancelled(cancelled)
                    if logical_size is not None:
                        self._size_cache[image_id] = logical_size
                        return logical_size
                    if len(header) >= info.file_size or not chunk:
                        return None
                return None
        except ImageSourceError:
            raise
        except Exception:
            return None
        finally:
            self._finish_request(image_id, cancelled)

    def probe_image_is_animated(self, image_id: str) -> bool | None:
        """Inspect one ZIP image header without allocating pixel storage."""

        if Path(image_id).suffix.casefold() in {'.svg', '.ai'}:
            return False

        if Path(image_id).suffix.casefold() in PSD_EXTENSIONS:
            return False
        if Path(image_id).suffix.casefold() in CREATIVE_PROJECT_EXTENSIONS:
            return False
        if Path(image_id).suffix.casefold() not in PNG_EXTENSIONS | {".webp"}:
            return None
        with self._lock:
            if image_id in self._animation_cache:
                return self._animation_cache[image_id]
        cancelled = self._begin_request(image_id)
        try:
            self._raise_if_cancelled(cancelled)
            with self._lock:
                try:
                    info = self._zip.getinfo(image_id)
                except KeyError as exc:
                    raise ImageSourceError(
                        tr('書庫内の画像が見つかりません: {p0}', p0=image_id),
                        code=ArchiveErrorCode.ENTRY_NOT_FOUND.value,
                    ) from exc
                if info.file_size > MAX_IMAGE_ENTRY_BYTES:
                    raise ImageSourceError(
                        tr('書庫内の画像が大きすぎます。'),
                        code=ArchiveErrorCode.ENTRY_TOO_LARGE.value,
                    )
                with self._zip.open(info, "r") as entry:
                    data = entry.read(_ANIMATION_PROBE_BYTES)
            self._raise_if_cancelled(cancelled)
            result = _probe_animation_from_header(
                data,
                Path(image_id).suffix.casefold(),
            )
            if result is None:
                return None
            with self._lock:
                self._animation_cache[image_id] = result
            return result
        except ImageSourceError:
            raise
        except Exception:
            return None
        finally:
            self._finish_request(image_id, cancelled)

    def probe_jpeg_size(self, image_id: str) -> tuple[int, int] | None:
        if Path(image_id).suffix.casefold() not in {".jpg", ".jpeg", ".jpe"}:
            return None
        return self.probe_image_size(image_id)

    def _begin_request(self, image_id: str) -> threading.Event:
        cancelled = source_request_token()
        with self._active_lock:
            if self._closed.is_set():
                cancelled.set()
            self._active_requests.setdefault(image_id, set()).add(cancelled)
        return cancelled

    def _finish_request(
        self,
        image_id: str,
        cancelled: threading.Event,
    ) -> None:
        close_zip = False
        with self._active_lock:
            requests = self._active_requests.get(image_id)
            if requests is not None:
                requests.discard(cancelled)
                if not requests:
                    self._active_requests.pop(image_id, None)
            if (
                self._closed.is_set()
                and not self._active_requests
                and not self._zip_closed
            ):
                self._zip_closed = True
                close_zip = True
        if close_zip:
            with self._lock:
                self._zip.close()

    @staticmethod
    def _raise_if_cancelled(cancelled: threading.Event) -> None:
        if cancelled.is_set():
            raise ImageSourceError(
                tr('ZIP画像の読み込みを中止しました。'),
                code=ArchiveErrorCode.PROCESS_CANCELLED.value,
            )

    def _read_entry_stream(
        self,
        image_id: str,
        cancelled: threading.Event,
    ) -> io.BytesIO:
        self._raise_if_cancelled(cancelled)
        buffer = io.BytesIO()
        with self._lock:
            try:
                info = self._zip.getinfo(image_id)
            except KeyError as exc:
                raise ImageSourceError(
                    tr('書庫内の画像が見つかりません: {p0}', p0=image_id),
                    code=ArchiveErrorCode.ENTRY_NOT_FOUND.value,
                ) from exc
            if info.file_size > MAX_IMAGE_ENTRY_BYTES:
                raise ImageSourceError(
                    tr('書庫内の画像が大きすぎます。'),
                    code=ArchiveErrorCode.ENTRY_TOO_LARGE.value,
                )
            self._raise_if_cancelled(cancelled)
            if info.file_size:
                buffer.seek(info.file_size - 1)
                buffer.write(b"\0")
                buffer.seek(0)
            self._raise_if_cancelled(cancelled)
            total = 0
            with self._zip.open(info, "r") as file:
                while True:
                    self._raise_if_cancelled(cancelled)
                    chunk = file.read(self._entry_read_chunk_bytes(info))
                    self._raise_if_cancelled(cancelled)
                    if not chunk:
                        break
                    total += len(chunk)
                    if total > MAX_IMAGE_ENTRY_BYTES:
                        raise ImageSourceError(
                            tr('書庫内の画像が大きすぎます。'),
                            code=ArchiveErrorCode.ENTRY_TOO_LARGE.value,
                        )
                    buffer.write(chunk)
        buffer.truncate(total)
        buffer.seek(0)
        return buffer

    def _read_entry_qbytearray(
        self,
        image_id: str,
        cancelled: threading.Event,
    ) -> tuple[QByteArray, int]:
        self._raise_if_cancelled(cancelled)
        payload = QByteArray()
        read_calls = 0
        with ExitStack() as source_lock:
            source_lock.enter_context(self._lock)
            try:
                info = self._zip.getinfo(image_id)
            except KeyError as exc:
                raise ImageSourceError(
                    tr('書庫内の画像が見つかりません: {p0}', p0=image_id),
                    code=ArchiveErrorCode.ENTRY_NOT_FOUND.value,
                ) from exc
            if info.file_size > MAX_IMAGE_ENTRY_BYTES:
                raise ImageSourceError(
                    tr('書庫内の画像が大きすぎます。'),
                    code=ArchiveErrorCode.ENTRY_TOO_LARGE.value,
                )
            payload.reserve(max(0, int(info.file_size)))
            self._raise_if_cancelled(cancelled)
            total = 0
            with self._zip.open(info, "r") as file:
                if info.compress_type == zipfile.ZIP_DEFLATED:
                    # Each ZipExtFile owns its decompressor and CRC state;
                    # zipfile's shared-file lock still serializes raw reads.
                    # The registered request keeps the archive alive until
                    # this entry closes. Leave other compression serialized,
                    # including entry open/close, to preserve seek order.
                    source_lock.close()
                while True:
                    self._raise_if_cancelled(cancelled)
                    chunk = file.read(self._entry_read_chunk_bytes(info))
                    read_calls += 1
                    self._raise_if_cancelled(cancelled)
                    if not chunk:
                        break
                    total += len(chunk)
                    if total > MAX_IMAGE_ENTRY_BYTES:
                        raise ImageSourceError(
                            tr('書庫内の画像が大きすぎます。'),
                            code=ArchiveErrorCode.ENTRY_TOO_LARGE.value,
                        )
                    payload.append(chunk)
        return payload, read_calls

    def _entry_read_chunk_bytes(self, info: zipfile.ZipInfo) -> int:
        # Large deflated JPEGs spend measurable time copying ZipExtFile/zlib
        # output buffers at 1 MiB. A smaller block reduces that cost while the
        # final payload is still preallocated once. Stored entries keep large
        # reads; explicit smaller test/cancellation limits remain effective.
        if info.compress_type == zipfile.ZIP_DEFLATED:
            return min(self._READ_CHUNK_BYTES, 128 * 1024)
        return self._READ_CHUNK_BYTES

    @property
    def read_ahead_reserved_bytes(self) -> int:
        return self._read_ahead.reserved_bytes if self._read_ahead is not None else 0

    @property
    def read_ahead_busy(self) -> bool:
        return self._read_ahead.busy if self._read_ahead is not None else False

    @property
    def read_ahead_completed(self):
        return self._read_ahead.signals.completed if self._read_ahead is not None else None

    def wait_read_ahead(self, timeout: float) -> bool:
        return self._read_ahead.wait(timeout) if self._read_ahead is not None else True

    def configure_read_ahead(self, chain: tuple[str, ...], byte_budget: int) -> None:
        from .zip_read_ahead import ZipReadAhead

        # One cumulative byte budget owns both already-completed near payloads
        # and the next encoded read. Keeping current chain entries here lets a
        # prefetched page survive reconfiguration when it becomes current.
        budget = min(max(0, int(byte_budget)), 32 * 1024 * 1024)
        next_reads: dict[str, tuple[str, int]] = {}
        keep: set[str] = set()

        for image_id in chain:
            info = self._zip.NameToInfo.get(image_id)
            if (
                info is not None
                and 0 < info.file_size <= budget
                and info.compress_type == zipfile.ZIP_DEFLATED
                and Path(image_id).suffix.casefold()
                in {".jpg", ".jpeg", ".jpe"}
            ):
                keep.add(image_id)

        for trigger, next_id in zip(chain, chain[1:]):
            info = self._zip.NameToInfo.get(next_id)
            eligible = bool(
                next_id in keep
                and info is not None
            )
            if not eligible:
                # Never leapfrog a nearer non-ring-compatible page.
                break
            next_reads[trigger] = (next_id, int(info.file_size))

        if self._read_ahead is None and next_reads and not self._closed.is_set():
            self._read_ahead = ZipReadAhead(
                self._read_ahead_payload,
                max_items=4,
            )
        if self._read_ahead is not None:
            self._read_ahead.configure(
                next_reads,
                keep,
                byte_budget=budget,
            )

    def _read_ahead_payload(self, image_id: str, cancelled: threading.Event) -> tuple[QByteArray, int]:
        with self._active_lock:
            if self._closed.is_set():
                cancelled.set()
            self._active_requests.setdefault(image_id, set()).add(cancelled)
        try:
            return self._read_entry_qbytearray(image_id, cancelled)
        finally:
            self._finish_request(image_id, cancelled)

    def cancel_read_ahead(self) -> None:
        if self._read_ahead is not None:
            self._read_ahead.cancel()

    def cancel_image_request(self, image_id: str) -> None:
        with self._active_lock:
            for cancelled in tuple(
                self._active_requests.get(image_id, ())
            ):
                if not isinstance(cancelled, SourceRequestToken):
                    cancelled.set()

    def display_path(self, image_id: str) -> str:
        display_name = getattr(self, "_display_names", {}).get(image_id, image_id)
        return f"{self.source_path}!/{display_name}"

    def file_size(self, image_id: str) -> int | None:
        try:
            return self._zip.getinfo(image_id).file_size
        except KeyError:
            return None

    def fork_for_thumbnail(self) -> ImageSource:
        source = ZipImageSource(
            self.source_path,
            sort_descending=self.sort_descending,
        )
        source.vector_pdfium_service = self.vector_pdfium_service
        return source

    def close(self) -> None:
        close_zip = False
        with self._active_lock:
            self._closed.set()
            for requests in tuple(self._active_requests.values()):
                for cancelled in tuple(requests):
                    cancelled.set()
            if not self._active_requests and not self._zip_closed:
                self._zip_closed = True
                close_zip = True
        if self._read_ahead is not None:
            self._read_ahead.close()
        # Do not make the UI wait for a running decoder that owns _lock.
        # The final _finish_request closes the persistent ZipFile instead.
        if close_zip:
            with self._lock:
                self._zip.close()

    @staticmethod
    def _decode_display_name(info: zipfile.ZipInfo) -> str:
        if info.flag_bits & 0x800:
            return info.filename
        try:
            return info.filename.encode("cp437").decode("cp932")
        except UnicodeError:
            return info.filename


class SevenZipImageSource(ImageSource):
    supports_scoped_cancellation = True
    load_sizes_lazily = True
    compatible_jpeg_unknown_area_multiplier = 4

    def __init__(
        self,
        archive_path: str | Path,
        *,
        backend,
        sort_descending: bool = False,
        cancel_token=None,
        listing_snapshot: SevenZipListingSnapshot | None = None,
    ) -> None:
        super().__init__(archive_path)
        self.backend = backend
        require_local(archive_path)
        self.sort_descending = sort_descending
        self._closed = threading.Event()
        self._active_lock = threading.RLock()
        self._active_requests: dict[str, set[threading.Event]] = {}
        # No worker/process or disk store of its own. The book's existing
        # runtime grants this completed-payload LRU a resident byte reserve.
        self._payloads: OrderedDict[str, bytes] = OrderedDict()
        self._payload_bytes = 0
        self._payload_budget = 0
        self._payload_hits = 0
        self._archive_stamp = self._stat_archive()
        # A first-volume stat cannot validate other volumes. Keep the existing
        # backend behavior, without adding retained payloads for these books.
        self._payload_retention_safe = not (
            re.search(r"(?i)\.part\d+\.rar$", self.source_path.name)
            or self.source_path.with_suffix(".r00").exists()
        )
        try:
            if listing_snapshot is None:
                # Keep this open and its thumbnail forks on the same reader
                # when another Viewer reopens the path with a different CLI.
                listing, self.backend = list_archive_with_reader(
                    backend, str(self.source_path),
                    cancel_token=cancel_token,
                )
                entries = tuple(
                    select_image_entries(
                        listing,
                        SUPPORTED_EXTENSIONS,
                        descending=sort_descending,
                    )
                )
            else:
                listing = listing_snapshot.listing
                entries = listing_snapshot.image_entries
            if listing.encrypted:
                raise ArchiveBackendError(ArchiveErrorCode.PASSWORD_REQUIRED)
        except ArchiveBackendError as exc:
            raise ImageSourceError(
                exc.user_message,
                code=exc.code.value,
            ) from exc
        if not entries:
            raise ImageSourceError(
                tr('表示可能な画像がありません。'),
                code="no_images",
            )
        self.listing = listing
        self.solid = listing.solid
        self._entries = entries
        self._entry_by_id = {entry.path: entry for entry in entries}
        self._listing_snapshot = SevenZipListingSnapshot(listing, entries)

    def list_images(self) -> list[str]:
        return [entry.path for entry in self._entries]

    def _stat_archive(self) -> tuple[int, ...] | None:
        try:
            stat = self.source_path.stat()
            return (stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns)
        except OSError:
            return None

    def validate_archive(self) -> None:
        if self._archive_stamp != self._stat_archive():
            self.close()
            raise ImageSourceError(tr('書庫が変更されました。開き直してください。'), code="source_changed")
        if self._closed.is_set():
            raise ImageSourceError(tr('読み込みを中止しました。'), code=ArchiveErrorCode.PROCESS_CANCELLED.value)

    @property
    def payload_cache_bytes(self) -> int:
        with self._active_lock:
            return self._payload_bytes

    @property
    def payload_cache_hits(self) -> int:
        with self._active_lock:
            return self._payload_hits

    @property
    def payload_cache_budget(self) -> int:
        with self._active_lock:
            return self._payload_budget

    def set_payload_cache_budget(self, byte_budget: int) -> None:
        with self._active_lock:
            self._payload_budget = max(0, int(byte_budget)) if self._payload_retention_safe else 0
            self._trim_payloads()

    def _trim_payloads(self) -> None:
        while self._payload_bytes > self._payload_budget and self._payloads:
            _key, data = self._payloads.popitem(last=False)
            self._payload_bytes -= len(data)

    def _read_payload(self, image_id: str) -> bytes:
        entry = self._entry_by_id.get(image_id)
        if entry is None:
            raise ImageSourceError(
                tr('書庫内の画像が見つかりません。'),
                code=ArchiveErrorCode.ENTRY_NOT_FOUND.value,
            )
        if entry.size is not None and entry.size > MAX_IMAGE_ENTRY_BYTES:
            raise ImageSourceError(
                tr('書庫内の画像が大きすぎます。'),
                code=ArchiveErrorCode.ENTRY_TOO_LARGE.value,
            )
        cancelled = source_request_token()
        self.validate_archive()
        with self._active_lock:
            # A cancelled job must not decode even a retained payload. It no
            # longer owns useful work, while another job may still use this
            # source and its cache.
            if cancelled.is_set() or self._closed.is_set():
                raise ImageSourceError(tr('読み込みを中止しました。'), code=ArchiveErrorCode.PROCESS_CANCELLED.value)
            cached = self._payloads.get(image_id)
            if cached is not None:
                self._payloads.move_to_end(image_id)
                self._payload_hits += 1
                return cached
            self._active_requests.setdefault(image_id, set()).add(cancelled)
        try:
            data = self.backend.read_entry(
                str(self.source_path),
                entry.extraction_path,
                cancel_token=cancelled,
                maximum_bytes=(
                    min(MAX_IMAGE_ENTRY_BYTES, entry.size)
                    if entry.size is not None
                    else MAX_IMAGE_ENTRY_BYTES
                ),
            )
            self.validate_archive()
            if not data or len(data) > MAX_IMAGE_ENTRY_BYTES or (
                entry.size is not None and len(data) != entry.size
            ):
                raise ImageSourceError(tr('書庫内の画像データが不完全です。'), code="invalid_entry_size")
            with self._active_lock:
                if cancelled.is_set() or self._closed.is_set():
                    raise ImageSourceError(tr('読み込みを中止しました。'), code=ArchiveErrorCode.PROCESS_CANCELLED.value)
                if len(data) <= self._payload_budget and self._archive_stamp is not None:
                    previous = self._payloads.pop(image_id, None)
                    if previous is not None:
                        self._payload_bytes -= len(previous)
                    self._payloads[image_id] = data
                    self._payload_bytes += len(data)
                    self._trim_payloads()
            return data
        except ArchiveBackendError as exc:
            raise ImageSourceError(
                exc.user_message,
                code=exc.code.value,
            ) from exc
        except ImageSourceError:
            raise
        except Exception as exc:
            raise ImageSourceError(
                tr('書庫内の画像を読み込めません: {p0}', p0=image_id),
                code="decode_failed",
            ) from exc
        finally:
            with self._active_lock:
                requests = self._active_requests.get(image_id)
                if requests is not None:
                    requests.discard(cancelled)
                    if not requests:
                        self._active_requests.pop(image_id, None)

    def read_animation_payload(self, image_id: str) -> bytes | None:
        try:
            return self._read_payload(image_id)
        except Exception:
            return None

    def open_image(self, image_id: str) -> Image.Image:
        if Path(image_id).suffix.casefold() in {'.svg', '.ai'}:
            return self._open_vector_image(image_id)
        _require_image_decoder(image_id)
        data = self._read_payload(image_id)
        try:
            if Path(image_id).suffix.casefold() in PSD_EXTENSIONS:
                result = decode_psd_image(data)
                setattr(result, "_nivis_source_is_animated", False)
                return result
            suffix = Path(image_id).suffix.casefold()
            if suffix in CREATIVE_PROJECT_EXTENSIONS:
                result = decode_creative_image(data, suffix=suffix)
                setattr(result, "_nivis_source_is_animated", False)
                return result
            with io.BytesIO(data) as stream, Image.open(stream) as image:
                image.seek(0)
                animated = bool(getattr(image, "is_animated", False)
                                or int(getattr(image, "n_frames", 1)) != 1)
                result = _orient_first_frame(image, animated=animated)
                setattr(result, "_nivis_source_is_animated", animated)
                return result
        except Exception as exc:
            self._discard_payload(image_id)
            raise ImageSourceError(tr('書庫内の画像を読み込めません: {p0}', p0=image_id), code="decode_failed") from exc

    def open_thumbnail_image(
        self, image_id: str, *, minimum_long_edge: int
    ) -> Image.Image:
        if Path(image_id).suffix.casefold() in {'.svg', '.ai'}:
            return self._open_vector_image(image_id, (minimum_long_edge, minimum_long_edge))
        suffix = Path(image_id).suffix.casefold()
        if (
            suffix not in PSD_EXTENSIONS
            and suffix not in CREATIVE_PROJECT_EXTENSIONS
        ):
            return self.open_image(image_id)
        try:
            data = self._read_payload(image_id)
            if suffix in PSD_EXTENSIONS:
                return decode_psd_thumbnail(
                    data,
                    minimum_long_edge=minimum_long_edge,
                )
            return decode_creative_thumbnail(
                data,
                suffix=suffix,
                minimum_long_edge=minimum_long_edge,
            )
        except ImageSourceError:
            raise
        except Exception as exc:
            self._discard_payload(image_id)
            raise ImageSourceError(
                tr('書庫内の画像を読み込めません: {p0}', p0=image_id),
                code="decode_failed",
            ) from exc

    def _discard_payload(self, image_id: str) -> None:
        with self._active_lock:
            data = self._payloads.pop(image_id, None)
            if data is not None:
                self._payload_bytes -= len(data)

    def open_compatible_jpeg_at_most(
        self, image_id: str, maximum_size: JpegMaximumSize,
    ) -> StreamedJpegDecode | None:
        if Path(image_id).suffix.casefold() not in {".jpg", ".jpeg", ".jpe"}:
            return None
        data = self._read_payload(image_id)
        decoded = _read_folder_compatible_jpeg_at_most(data, maximum_size)
        if decoded is None:
            self._discard_payload(image_id)
            raise ImageSourceError(tr('JPEGを読み込めません: {p0}', p0=image_id), code="decode_failed")
        image, original_size = decoded
        return StreamedJpegDecode(image, original_size, len(data), 1,
                                  "external-payload-pillow-draft", 1)

    def open_qimage_at_most(
        self, image_id: str, maximum_size: JpegMaximumSize,
    ) -> tuple[QImage, tuple[int, int]] | None:
        decoded = self.open_compatible_jpeg_at_most(image_id, maximum_size)
        return (decoded.qimage, decoded.original_size) if decoded is not None else None

    def estimate_compatible_jpeg_size(self, logical_size, maximum_size):
        return jpeg_native_reduction_size(logical_size, maximum_size)

    def probe_image_size(self, image_id: str) -> tuple[int, int] | None:
        if Path(image_id).suffix.casefold() in {'.svg', '.ai'}:
            return self.render_vector(image_id, probe=True)
        _require_image_decoder(image_id)
        data = self._read_payload(image_id)
        try:
            if Path(image_id).suffix.casefold() in PSD_EXTENSIONS:
                logical = probe_psd_size_from_header(
                    data[:PSD_HEADER_SIZE]
                )
                if logical is None:
                    raise ValueError("invalid PSD/PSB header")
                return logical
            suffix = Path(image_id).suffix.casefold()
            if suffix in CREATIVE_PROJECT_EXTENSIONS:
                logical = probe_creative_image_size(
                    data,
                    suffix=suffix,
                )
                if logical is None:
                    raise ValueError("invalid creative-project header")
                return logical
            with Image.open(io.BytesIO(data)) as image:
                width, height = image.size
                if image.getexif().get(274, 1) in {5, 6, 7, 8}:
                    width, height = height, width
                return width, height
        except Exception as exc:
            self._discard_payload(image_id)
            raise ImageSourceError(tr('画像ヘッダーを読み込めません: {p0}', p0=image_id), code="decode_failed") from exc

    def cancel_image_request(self, image_id: str) -> None:
        with self._active_lock:
            for cancelled in tuple(self._active_requests.get(image_id, ())):
                if not isinstance(cancelled, SourceRequestToken):
                    cancelled.set()

    def display_path(self, image_id: str) -> str:
        return f"{self.source_path}!/{image_id}"

    def file_size(self, image_id: str) -> int | None:
        entry = self._entry_by_id.get(image_id)
        return entry.size if entry is not None else None

    def fork_for_thumbnail(self) -> ImageSource:
        source = SevenZipImageSource(
            self.source_path,
            backend=self.backend,
            sort_descending=self.sort_descending,
            listing_snapshot=self._listing_snapshot,
        )
        source.vector_pdfium_service = self.vector_pdfium_service
        return source

    def close(self) -> None:
        self._closed.set()
        with self._active_lock:
            self._payloads.clear()
            self._payload_bytes = 0
            for requests in tuple(self._active_requests.values()):
                for cancelled in tuple(requests):
                    cancelled.set()


def _create_image_source(
    path: str | Path,
    *,
    recursive_folder: bool = False,
    sort_descending: bool = False,
    use_zippla_cover: bool = False,
    archive_backend_registry=None,
    pdfium_service=None,
    pdf_render_base_dpi: int = 96,
    pdf_render_annotations: bool = True,
    cancel_token=None,
    folder_snapshot: FolderListingSnapshot | None = None,
) -> tuple[ImageSource, str | None]:
    target = Path(path)
    try:
        require_local(target)
    except OnlineOnlyError as exc:
        raise ImageSourceError(str(exc), code='online_only') from exc
    selected_image: str | None = None

    if target.is_dir():
        return FolderImageSource(
            target, recursive=recursive_folder, sort_descending=sort_descending,
            use_zippla_cover=use_zippla_cover,
        ), None

    suffix = target.suffix.lower()
    if suffix in PDF_EXTENSIONS:
        if pdfium_service is None:
            raise ImageSourceError(
                tr('PDFレンダリング機能を利用できません。'),
                code="backend_unavailable",
            )
        from .pdf_image_source import PdfImageSource

        return (
            PdfImageSource(
                target,
                pdfium_service=pdfium_service,
                cancel_token=cancel_token,
                base_dpi=pdf_render_base_dpi,
                draw_annotations=pdf_render_annotations,
            ),
            None,
        )
    if suffix in ZIP_ARCHIVE_EXTENSIONS:
        return ZipImageSource(target, sort_descending=sort_descending), None
    if suffix in EXTERNAL_ARCHIVE_EXTENSIONS:
        backend = (
            archive_backend_registry.backend_for_path(target)
            if archive_backend_registry is not None
            else None
        )
        if backend is None:
            raise ImageSourceError(
                tr('RAR／7zの閲覧には7-Zipが必要です。設定から実行ファイルを指定してください。'),
                code=ArchiveErrorCode.BACKEND_NOT_FOUND.value,
            )
        return (
            SevenZipImageSource(
                target,
                backend=backend,
                sort_descending=sort_descending,
                cancel_token=cancel_token,
            ),
            None,
        )

    if target.is_file() and suffix in SUPPORTED_EXTENSIONS:
        snapshot_paths: tuple[str, ...] | None = None
        snapshot_file_sizes: tuple[tuple[str, int | None], ...] | None = None
        selected_from_snapshot: str | None = None
        if (
            folder_snapshot is not None
            and not recursive_folder
            and _path_identity_key(folder_snapshot.folder)
            == _path_identity_key(target.parent)
        ):
            target_key = _path_identity_key(target)
            selected_from_snapshot = next(
                (
                    image_id
                    for image_id in folder_snapshot.image_ids
                    if _path_identity_key(image_id) == target_key
                ),
                None,
            )
            if selected_from_snapshot is not None:
                snapshot_paths = folder_snapshot.image_ids
                snapshot_file_sizes = tuple(
                    (image_id, file_size)
                    for image_id, file_size, _modified_time_ns
                    in folder_snapshot.fingerprints
                )
        source = FolderImageSource(
            target.parent,
            recursive=recursive_folder,
            sort_descending=sort_descending,
            use_zippla_cover=use_zippla_cover,
            image_snapshot=snapshot_paths,
            file_size_snapshot=snapshot_file_sizes,
            listing_snapshot=(
                folder_snapshot if snapshot_paths is not None else None
            ),
        )
        selected_image = selected_from_snapshot or str(target)
        if snapshot_paths is not None and source.index_for_path(selected_image) < 0:
            # Unknown/cloud admission can fail after the target guard passed.
            # Do not let PageModel's missing-selection fallback open another page.
            source.close()
            raise ImageSourceError(tr('画像を読み込めません: {p0}', p0=selected_image))
        return source, selected_image

    raise ImageSourceError(tr('対応していない形式です: {p0}', p0=target))


def _path_identity_key(path: str | Path) -> str:
    return os.path.normcase(
        os.path.abspath(os.path.normpath(os.fspath(path)))
    ).casefold()


def create_image_source(path, **kwargs):
    source, selected = _create_image_source(path, **kwargs)
    source.vector_pdfium_service = kwargs.get('pdfium_service')
    return source, selected
