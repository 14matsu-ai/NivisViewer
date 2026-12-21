from __future__ import annotations

import sys
from pathlib import Path

from PySide6.QtCore import QEvent, QObject
from PySide6.QtGui import QIcon, QPlatformSurfaceEvent
from PySide6.QtWidgets import QApplication, QMainWindow, QWidget

from .windows_app_id import set_taskbar_identity


APP_ICON_RELATIVE_PATH = Path("assets") / "icons" / "nivisviewer.ico"


def application_icon_path(resource_dir: str | Path) -> Path:
    return Path(resource_dir) / APP_ICON_RELATIVE_PATH


def load_application_icon(resource_dir: str | Path) -> QIcon:
    return QIcon(str(application_icon_path(resource_dir)))


def install_application_icon(
    application: QApplication,
    resource_dir: str | Path,
) -> bool:
    icon = load_application_icon(resource_dir)
    if icon.isNull():
        return False
    application.setWindowIcon(icon)
    return True


def install_window_icon(window: QWidget) -> bool:
    application = QApplication.instance()
    if application is None:
        return False
    if (
        isinstance(window, QMainWindow)
        and sys.platform == "win32"
        and getattr(sys, "frozen", False)
        and application.platformName() == "windows"
        and window.findChild(_TaskbarIdentity) is None
    ):
        _TaskbarIdentity(window, sys.executable)
    icon = application.windowIcon()
    if icon.isNull():
        return False
    window.setWindowIcon(icon)
    return True


class _TaskbarIdentity(QObject):
    """Keep the taskbar properties attached to the current native window only."""

    def __init__(self, window: QMainWindow, executable: str) -> None:
        super().__init__(window)
        self._executable = executable
        self._hwnd = 0
        window.installEventFilter(self)
        self._attach(window)

    def _attach(self, window: QWidget) -> None:
        # Unlike winId(), this never forces creation of a native window.
        hwnd = int(window.internalWinId() or 0)
        if hwnd != self._hwnd:
            self._hwnd = 0
            if hwnd and set_taskbar_identity(hwnd, self._executable):
                self._hwnd = hwnd

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        kind = event.type()
        if kind in (QEvent.Type.WinIdChange, QEvent.Type.Show):
            self._attach(watched)
        elif (
            kind == QEvent.Type.PlatformSurface and self._hwnd
            and isinstance(event, QPlatformSurfaceEvent)
            and event.surfaceEventType() == QPlatformSurfaceEvent.SurfaceEventType.SurfaceAboutToBeDestroyed
        ):
            hwnd, self._hwnd = self._hwnd, 0
            set_taskbar_identity(hwnd, None)
        return False
