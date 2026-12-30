"""Prepare one archive image for an external application off the GUI thread."""
from pathlib import Path
import os
import tempfile
from threading import Event
from weakref import finalize

from PySide6.QtCore import QObject, QRunnable, Signal

from .file_operation_identity import FileIdentity
from .image_source import create_image_source, ZipImageSource, SevenZipImageSource
from .raster_execution_budget import source_request_scope


class PendingExport:
    """Own only this newly created file until the external opener accepts it."""

    def __init__(self, path, stream):
        self.path = str(path)
        identity = FileIdentity.from_stat(os.fstat(stream.fileno()))
        self.cleanup = finalize(self, self._discard, path, identity)

    @staticmethod
    def _discard(path, identity):
        try:
            if identity.same_object_at(path):
                path.unlink()
            path.parent.rmdir()
        except OSError:
            pass

    def handed_off(self):
        self.cleanup.detach()


class _Signals(QObject):
    finished = Signal(object, object, object)


class ArchiveImageExport(QRunnable):
    def __init__(self, identity, book_path, image_id, directory, registry):
        super().__init__()
        self.identity = identity
        self.book_path = book_path
        self.image_id = image_id
        self.directory = Path(directory)
        self.registry = registry
        self.cancelled = Event()
        self.signals = _Signals()

    def run(self):
        source = None
        directory = None
        export = None
        error = None
        try:
            if self.cancelled.is_set():
                return
            source, _ = create_image_source(self.book_path, archive_backend_registry=self.registry,
                                            cancel_token=self.cancelled)
            if isinstance(source, ZipImageSource):
                with source._read_entry_stream(self.image_id, self.cancelled) as stream:
                    payload = stream.getvalue()
            elif isinstance(source, SevenZipImageSource):
                with source_request_scope(self.cancelled):
                    payload = source._read_payload(self.image_id)
            else:
                raise ValueError("Not an archive image")
            if self.cancelled.is_set():
                return
            self.directory.mkdir(parents=True, exist_ok=True)
            directory = Path(tempfile.mkdtemp(prefix="image-", dir=self.directory))
            # Preserve the original format, but never use archive paths for output.
            suffix = Path(self.image_id).suffix.lower()
            target = directory / ("image" + suffix)
            with target.open("xb") as stream:
                export = PendingExport(target, stream)
                stream.write(payload)
        except Exception as exc:
            error = str(exc)
        finally:
            if source is not None:
                try:
                    source.close()
                except Exception as exc:
                    error = error or str(exc)
            if error or self.cancelled.is_set():
                if export is not None:
                    export.cleanup()
                    export = None
                elif directory is not None:
                    try:
                        directory.rmdir()
                    except OSError:
                        pass
            self.signals.finished.emit(self.identity, export, error)
