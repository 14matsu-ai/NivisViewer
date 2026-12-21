from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest
from PySide6.QtCore import QEvent, Qt
from PySide6.QtWidgets import QDialog, QMainWindow, QWidget

from app import app_icon
from app.app_icon import (
    application_icon_path,
    install_application_icon,
    install_window_icon,
)


ROOT = Path(__file__).resolve().parents[1]


def test_application_icon_path_uses_resource_directory():
    assert application_icon_path(ROOT) == (
        ROOT / "assets" / "icons" / "nivisviewer.ico"
    )


@pytest.mark.parametrize(
    "relative_path",
    [
        "app/browser_window.py",
        "app/viewer_window.py",
        "app/settings_dialog.py",
        "app/diagnostics_dialog.py",
        "app/file_conflict_dialog.py",
    ],
)
def test_top_level_window_installs_application_icon(relative_path):
    source = (ROOT / relative_path).read_text(encoding="utf-8")
    assert "install_window_icon(self)" in source


def test_application_bootstrap_installs_official_icon():
    source = (ROOT / "main.py").read_text(encoding="utf-8")
    assert "install_application_icon(application, paths.resource_dir)" in source


def test_application_and_top_level_window_receive_official_icon(qapp):
    previous = qapp.windowIcon()
    window = QWidget()
    try:
        assert install_application_icon(qapp, ROOT)
        assert not qapp.windowIcon().isNull()
        assert install_window_icon(window)
        assert not window.windowIcon().isNull()
        assert window.windowIcon().cacheKey() == qapp.windowIcon().cacheKey()
    finally:
        window.close()
        qapp.setWindowIcon(previous)


def test_portable_taskbar_identity_tracks_each_window_and_native_recreation(qapp, monkeypatch):
    exe = r"C:\画像 ビューア\NivisViewer.exe"
    calls = []
    monkeypatch.setattr(app_icon, "sys", SimpleNamespace(platform="win32", frozen=True, executable=exe))
    monkeypatch.setattr(app_icon, "set_taskbar_identity", lambda h, path: calls.append((h, path)) or True)
    monkeypatch.setattr(qapp, "platformName", lambda: "windows")
    first, second, dialog = QMainWindow(), QMainWindow(), QDialog()
    try:
        for window in (first, first, second, dialog):
            install_window_icon(window)
            assert not window.internalWinId()
        assert not calls
        for window in (first, second, dialog):
            window.show()
        h1, h2 = first.internalWinId(), second.internalWinId()
        first.hide()
        first.show()
        qapp.sendEvent(first, QEvent(QEvent.Type.WinIdChange))
        assert calls == [(h1, exe), (h2, exe)]
        first.destroy()
        assert calls[-1] == (h1, None)
        first.show()
        h3 = first.internalWinId()
        assert calls[-1] == (h3, exe)
        first.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        first.close()
        qapp.sendPostedEvents(first, QEvent.Type.DeferredDelete)
        second.destroy()
        assert calls[2:] == [(h1, None), (h3, exe), (h3, None), (h2, None)]
    finally:
        dialog.close()
        second.close()


@pytest.mark.parametrize("frozen,platform", [(False, "windows"), (True, "offscreen")])
def test_taskbar_ignores_source_and_non_native_windows(qapp, monkeypatch, frozen, platform):
    monkeypatch.setattr(app_icon, "sys", SimpleNamespace(platform="win32", frozen=frozen))
    monkeypatch.setattr(qapp, "platformName", lambda: platform)
    window = QMainWindow()
    install_window_icon(window)
    assert window.findChild(app_icon._TaskbarIdentity) is None
