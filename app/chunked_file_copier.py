from __future__ import annotations

from .i18n import tr


from contextlib import contextmanager
from dataclasses import replace
import logging
import os
import shutil
import stat
import uuid
from pathlib import Path
from threading import Event
from time import monotonic
from typing import Callable

from .file_operation_undo import UndoStamp, publication_stamp
from .file_operation_identity import FileIdentity
from .file_operation_artifact import FileOperationArtifactPolicy


_LOG = logging.getLogger("nivisviewer.file_operation")


class CopyCancelled(Exception):
    pass


ByteProgressCallback = Callable[[int], None]


if os.name == "nt":
    import ctypes
    import msvcrt
    from ctypes import wintypes

    _kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    _create = _kernel.CreateFileW
    _create.argtypes = (wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p,
                        wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE)
    _create.restype = wintypes.HANDLE
    _kernel.CloseHandle.argtypes = (wintypes.HANDLE,)


def _exclusive_output(path: str, flags: int) -> int:
    if os.name != "nt":
        return os.open(path, flags, 0o600)
    # GENERIC_WRITE, FILE_SHARE_READ, CREATE_NEW. Deny competing writers
    # until even a partial output has been identified through its handle.
    handle = _create(path, 0x40000000, 1, None, 1, 0x80, None)
    if handle == ctypes.c_void_p(-1).value:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        return msvcrt.open_osfhandle(handle, os.O_WRONLY | os.O_BINARY)
    except BaseException:
        _kernel.CloseHandle(handle)
        raise


def output_stamp(identity: FileIdentity) -> UndoStamp:
    if not identity.is_normal or identity.is_directory or not identity.device:
        raise OSError(tr("stagingの完成を確認できません"))
    return UndoStamp(identity.device, identity.inode, stat.S_IFREG, identity.size, identity.modified_ns)


@contextmanager
def tracked_output(path: str, record: Callable[[FileIdentity], None]):
    with open(path, "xb", opener=_exclusive_output) as output:
        try:
            yield output
        finally:
            try:
                output.flush()
            finally:
                record(FileIdentity.from_stat(os.fstat(output.fileno())))


class ChunkedFileCopier:
    def __init__(self, *, chunk_size: int = 4 * 1024 * 1024) -> None:
        self.chunk_size = max(64 * 1024, min(8 * 1024 * 1024, int(chunk_size)))

    def copy(
        self,
        source: str | Path,
        destination: str | Path,
        *,
        cancelled: Event | None = None,
        progress: ByteProgressCallback | None = None,
        replace: bool = False,
    ) -> int:
        source_path = os.fspath(source)
        destination_path = os.fspath(destination)
        cancel = cancelled or Event()
        if FileOperationArtifactPolicy.is_internal_operation_artifact(
            destination_path
        ):
            raise ValueError(tr('内部一時ファイルを最終destinationに指定できません'))
        temporary = FileOperationArtifactPolicy.create_staging_path(
            destination_path,
            uuid.uuid4().hex,
            uuid.uuid4().hex,
        )
        parent = FileOperationArtifactPolicy.parent_stamp(temporary)
        previous = publication_stamp(destination_path) if replace else None
        if replace and os.path.lexists(destination_path) and (not previous or previous.kind != stat.S_IFREG):
            raise FileExistsError(destination_path)
        stamps = {}
        published = False

        def record(identity: FileIdentity) -> None:
            stamps[""] = output_stamp(identity)

        try:
            copied = self.copy_to_staging(
                source_path,
                temporary,
                cancelled=cancel,
                progress=progress, record_output=record,
            )
            if cancel.is_set():
                raise CopyCancelled
            if (not parent.same_directory(publication_stamp(os.path.dirname(temporary)))
                    or not stamps or publication_stamp(temporary) != stamps[""]):
                raise OSError(tr('stagingの完成を確認できません'))
            if previous:
                if publication_stamp(destination_path) != previous:
                    raise FileExistsError(destination_path)
                os.replace(temporary, destination_path)
            else:
                os.rename(temporary, destination_path)
            published = True
            if publication_stamp(destination_path) != stamps[""]:
                raise OSError(tr('コピー公開後の事後条件を満たしていません'))
            return copied
        except BaseException as exc:
            if not published:
                cleanup = FileOperationArtifactPolicy.cleanup_owned(temporary, stamps, parent)
                if not cleanup.removed:
                    exc.add_note(f"{cleanup.path}: {cleanup.error_message}")
            raise

    def copy_to_staging(
        self,
        source: str | Path,
        staging: str | Path,
        *,
        cancelled: Event | None = None,
        progress: ByteProgressCallback | None = None,
        approved_source: FileIdentity | None = None,
        source_size: int | None = None,
        source_mtime: int | None = None,
        record_output: Callable[[FileIdentity], None] | None = None,
    ) -> int:
        """Copy bytes to an exact staging path without creating another temp."""
        source_path = os.fspath(source)
        staging_path = os.fspath(staging)
        cancel = cancelled or Event()
        started = stage_started = monotonic()
        stage = "source_size"
        try:
            if source_size is None or source_mtime is None:
                info = os.stat(source_path)
                source_size, source_mtime = info.st_size, info.st_mtime_ns
            expected = source_size
            copied = 0
            if cancel.is_set():
                raise CopyCancelled
            stage = "read_write"
            stage_started = monotonic()
            with open(source_path, "rb", buffering=0) as input_file:
                if approved_source is not None:
                    opened = FileIdentity.from_stat(os.fstat(input_file.fileno()))
                    if not approved_source.matches_open_file(opened):
                        raise FileExistsError("Source changed before copy")
                written = None

                def record(identity: FileIdentity) -> None:
                    nonlocal written
                    written = identity
                    if record_output is not None:
                        record_output(identity)

                with tracked_output(staging_path, record) as output_file:
                    while True:
                        if cancel.is_set():
                            raise CopyCancelled
                        block = input_file.read(self.chunk_size)
                        if not block:
                            break
                        output_file.write(block)
                        copied += len(block)
                        if progress is not None:
                            progress(len(block))
                    if (approved_source is not None and
                            FileIdentity.from_stat(os.fstat(input_file.fileno())) != opened):
                        raise FileExistsError("Source changed during copy")
                    stage = "flush"
                    stage_started = monotonic()
                    output_file.flush()
                    os.fsync(output_file.fileno())
            stage = "size_verification"
            stage_started = monotonic()
            if copied != expected or written is None or written.size != expected:
                raise OSError(
                    tr('コピーサイズが一致しません: expected={p0}, copied={p1}', p0=expected, p1=copied)
                )
            stage = "metadata"
            stage_started = monotonic()
            shutil.copystat(source_path, staging_path, follow_symlinks=False)
            # Preserve the handle identity. Only the expected metadata
            # changes here; callers verify it independently by path.
            record(replace(written, modified_ns=source_mtime))
            return copied
        except OSError as exc:
            now = monotonic()
            # Keep file/server names and the exception message out of normal logs.
            _LOG.warning(
                "file copy failure stage=%s stage_ms=%.1f elapsed_ms=%.1f "
                "error_type=%s errno=%s winerror=%s",
                stage, (now - stage_started) * 1000, (now - started) * 1000,
                type(exc).__name__, exc.errno, getattr(exc, "winerror", None),
            )
            raise

    @classmethod
    def find_temporary_files(
        cls,
        directory: str | Path,
    ) -> tuple[str, ...]:
        """Return only names created by this copier; never removes them."""
        found: list[str] = []
        try:
            with os.scandir(directory) as entries:
                for entry in entries:
                    if (
                        not entry.is_symlink()
                        and FileOperationArtifactPolicy.is_internal_operation_artifact(
                            entry.name
                        )
                    ):
                        found.append(entry.path)
        except OSError:
            return ()
        return tuple(found)
