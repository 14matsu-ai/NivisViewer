"""Read the cache-usage snapshot without waiting in the settings dialog."""

from collections.abc import Callable
from queue import Empty, SimpleQueue
from threading import Event, Thread

from PySide6.QtCore import QObject, QTimer, Signal


CacheStatisticsReader = Callable[[Event], dict[str, object] | int]


def _read_usage(reader, cancelled, mailbox):
    try:
        result = reader(cancelled)
    except Exception:
        result = None
    if not cancelled.is_set():
        mailbox.put(result)


class SettingsCacheUsage(QObject):
    completed = Signal(object)

    def __init__(self, parent):
        super().__init__(parent)
        self._request = None
        self._poll = QTimer(self)
        self._poll.setInterval(20)
        self._poll.timeout.connect(self._deliver)

    def start(self, reader: CacheStatisticsReader) -> None:
        self.cancel()
        cancelled, mailbox = Event(), SimpleQueue()
        self._request = cancelled, mailbox
        # The worker owns only data. Closing a dialog never joins a cache read.
        thread = Thread(
            target=_read_usage, args=(reader, cancelled, mailbox),
            name="settings-cache-usage", daemon=True,
        )
        try:
            thread.start()
        except RuntimeError:
            self.cancel()
            self.completed.emit(None)
        else:
            self._poll.start()

    def cancel(self) -> None:
        if self._request is not None:
            cancelled, _mailbox = self._request
            cancelled.set()
            self._request = None
        self._poll.stop()

    def _deliver(self) -> None:
        if self._request is None:
            return
        _cancelled, mailbox = self._request
        try:
            result = mailbox.get_nowait()
        except Empty:
            return
        self._request = None
        self._poll.stop()
        self.completed.emit(result)
