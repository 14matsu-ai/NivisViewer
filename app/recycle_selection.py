"""Capture the identity of a delete selection without doing UI-thread I/O."""
from __future__ import annotations

import os
from queue import Empty, SimpleQueue
from threading import Event, Thread

from PySide6.QtCore import QObject, QTimer, Signal

from .file_operation_identity import FileIdentity
from .i18n import tr


class RecyclePathHolds(QObject):
    """GUI-owned reservations shared by open requests and thumbnail reads."""

    changed = Signal(object)

    def __init__(self):
        super().__init__()
        self._roots: dict[int, set[str]] = {}
        self._waiting = {}
        self.snapshot: frozenset[str] = frozenset()

    def _publish(self):
        previous = self.snapshot
        self.snapshot = frozenset().union(*self._roots.values())
        if self.snapshot != previous:
            self.changed.emit(previous ^ self.snapshot)

    @staticmethod
    def _key(path):
        return os.path.normcase(os.path.abspath(os.path.normpath(path))).casefold()

    def hold(self, request, *, waiting=False) -> bool:
        key = request.request_id
        if key in self._roots:
            # Only the original waiting request can claim its reservation.
            if waiting or self._waiting.get(key) is not request:
                return False
            del self._waiting[key]
            return True
        self._roots[key] = {
            self._key(path) for path, identity in request.planned_sources if identity is not None
        }
        if waiting:
            self._waiting[key] = request
        self._publish()
        return True

    def release(self, request_id: int):
        self._waiting.pop(request_id, None)
        if self._roots.pop(request_id, None):
            self._publish()

    def contains(self, path) -> bool:
        return bool(self.snapshot) and self.matches(path, self.snapshot)

    @classmethod
    def matches(cls, path, roots: frozenset[str]) -> bool:
        if not roots:
            return False
        key = cls._key(path)
        while key:
            if key in roots:
                return True
            parent = os.path.dirname(key)
            if parent == key:
                break
            key = parent
        return False

    @staticmethod
    def message() -> str:
        return tr('ごみ箱への移動待ちのため開けません。操作をキャンセルすると開けます。')


def capture_recycle_sources(paths, cancelled):
    captured = {}
    for path in paths:
        if cancelled.is_set():
            break
        path = os.path.abspath(path)
        key = os.path.normcase(path)
        if key in captured:
            continue
        try:
            identity = FileIdentity.from_stat(os.lstat(path))
        except (OSError, ValueError):
            identity = None
        captured[key] = (path, identity if identity and identity.is_normal else None)
    return tuple(captured.values())


def _capture(paths, token, mailbox):
    # No Qt objects or GUI ownership in this thread. A stuck filesystem
    # query cannot make Qt's application/thread-pool teardown wait for it.
    mailbox.put(capture_recycle_sources(paths, token))


class RecycleSelection(QObject):
    captured = Signal(object, object)

    def __init__(self, parent):
        super().__init__(parent)
        self._token = None
        self._mailbox = None
        self._poll = QTimer(self)
        self._poll.setInterval(20)
        self._poll.timeout.connect(self._deliver)

    @property
    def pending(self):
        return self._token is not None

    def start(self, paths):
        if not paths or self.pending:
            return False
        self._token = Event()
        self._mailbox = SimpleQueue()
        Thread(target=_capture, args=(paths, self._token, self._mailbox),
               daemon=True, name='recycle-selection').start()
        self._poll.start()
        return True

    def cancel(self):
        if self._token is not None:
            self._token.set()
            self._token = None
            self._mailbox = None
        self._poll.stop()

    def is_current(self, token):
        return token is self._token

    def _deliver(self):
        token, mailbox = self._token, self._mailbox
        if mailbox is None:
            return
        try:
            sources = mailbox.get_nowait()
        except Empty:
            return
        self._poll.stop()
        try:
            self.captured.emit(token, sources)
        finally:
            if self._token is token:
                self._token = None
                self._mailbox = None
