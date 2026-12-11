from threading import Event, Thread, get_ident
from types import SimpleNamespace
from unittest.mock import Mock

from PIL import Image
from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import QWidget

from app.browser_model import BrowserItem, BrowserItemKind
from app.browser_window import BrowserWindow
from app.i18n import tr
from app.settings_dialog import SettingsDialog
from app.thumbnail_disk_cache import ThumbnailDiskCache
from app.thumbnail_provider import BrowserThumbnailProvider
from tests.test_application_controller import wait_until
from tests.test_settings_dialog import make_config


def test_browser_settings_constructs_only_viewer_and_saves_only_visited_drafts(tmp_path, qapp, monkeypatch):
    config = make_config(tmp_path)
    untouched = {
        "archive_backend_preference": "winrar",
        "seven_zip_executable": r"C:\Tools\7z.exe",
        "browser_wheel_scroll_mode": "custom",
        "ui_language": "en",
    }
    config.apply(untouched)
    real_dialog = SettingsDialog

    class CheckedDialog(real_dialog):
        def exec(self):
            self.show()
            assert self.tabs.currentIndex() == 0
            assert self._built_tabs == {"viewer"}
            assert [self.tabs.tabText(i) for i in range(self.tabs.count())] == [
                "Viewer", "Browser", tr("ファイル"), tr("書庫"), "Mouse",
                tr("Windows連携"), tr("ショートカット"), tr("一般"),
            ]
            assert "archive_backend_preference" not in self.values()
            self.gap_spin.setValue(27)
            self.tabs.setCurrentIndex(1)
            self.thumbnail_size_spin.setValue(199)
            self.tabs.setCurrentIndex(0)
            assert self.gap_spin.value() == 27
            self._reset_tab_draft("viewer")
            assert self.gap_spin.value() == config.DEFAULTS["gap"]
            self.gap_spin.setValue(32)
            self.tabs.setCurrentIndex(1)
            assert self.thumbnail_size_spin.value() == 199
            self.apply_settings()
            assert config.get("gap") == 32 and config.get("thumbnail_size") == 199
            self.thumbnail_size_spin.setValue(225)
            self.reject()

    class Provider(QObject):
        cache_cleared = Signal()

        def prepare_settings_cache_statistics(self):
            return lambda _cancelled: 0

        def clear_all_caches_async(self):
            self.cache_cleared.emit()

    monkeypatch.setattr("app.browser_window.SettingsDialog", CheckedDialog)
    parent = QWidget()
    parent.config = config
    parent._shutdown_prepared = False
    parent.pdfium_service = None
    parent.file_registration_service = None
    parent.archive_backend_registry = None
    parent.thumbnail_provider = Provider(parent)
    BrowserWindow.open_settings_dialog(parent)
    assert config.get("thumbnail_size") == 199
    assert all(config.get(key) == value for key, value in untouched.items())
    parent.deleteLater()
    qapp.processEvents()


def test_lazy_tabs_load_archives_windows_shortcuts_and_keep_ok_drafts(tmp_path, qapp):
    config = make_config(tmp_path)
    config.apply({
        "archive_backend_preference": "seven_zip",
        "viewer_slideshow_chord_enabled": False,
        "mouse_gestures_enabled": False,
    })
    registration = Mock()
    registration.get_status.return_value = SimpleNamespace(registered=False, error_message="")
    dialog = SettingsDialog(config, defer_tabs=True, file_registration_service=registration)
    try:
        dialog.show()
        dialog.gap_spin.setValue(31)
        assert dialog._built_tabs == {"viewer"}
        registration.get_status.assert_not_called()
        dialog.tabs.setCurrentIndex(3)
        assert dialog.archive_backend_combo.currentData() == "seven_zip"
        assert wait_until(qapp, lambda: dialog.winrar_redetect_button.isEnabled())
        dialog.tabs.setCurrentIndex(5)
        registration.get_status.assert_called_once()
        assert dialog.registration_status_label.text().startswith(tr("未登録{p0}", p0=""))
        dialog.tabs.setCurrentIndex(6)
        assert not dialog.viewer_slideshow_chord_checkbox.isChecked()
        dialog._reset_tab_draft("shortcuts_viewer")
        assert dialog.viewer_slideshow_chord_checkbox.isChecked()
        dialog.tabs.setCurrentIndex(4)
        assert not dialog.mouse_gestures_checkbox.isChecked()
        dialog.tabs.setCurrentIndex(0)
        assert dialog.gap_spin.value() == 31
        dialog.accept()
        assert config.get("gap") == 31
        assert config.get("viewer_slideshow_chord_enabled") is True
        assert config.get("archive_backend_preference") == "seven_zip"
        assert not dialog.isVisible()
    finally:
        dialog._prepare_application_shutdown(wait_msecs=2000)
        qapp.processEvents()


def test_real_disk_lock_is_off_gui_after_first_paint_and_late_result_reaches_browser(tmp_path, qapp, monkeypatch):
    cache = ThumbnailDiskCache(tmp_path / "cache")
    provider = BrowserThumbnailProvider(disk_cache=cache, disk_cache_enabled=True)
    holder_ready, unlock, reading = Event(), Event(), Event()
    events = []
    main_thread = get_ident()
    real_read = cache.statistics_when_available

    def read(cancelled):
        events.append(("disk", get_ident()))
        reading.set()
        return real_read(cancelled)

    monkeypatch.setattr(cache, "statistics_when_available", read)
    monkeypatch.setattr(provider, "cache_statistics", Mock(side_effect=AssertionError("GUI state read by worker")))

    def prepare():
        events.append(("snapshot", get_ident()))
        return provider.prepare_settings_cache_statistics()

    def hold():
        with cache._lock:
            holder_ready.set()
            unlock.wait(5)

    class MeasuredDialog(SettingsDialog):
        def paintEvent(self, event):
            super().paintEvent(event)
            if not events:
                events.append(("paint", get_ident()))

    holder = Thread(target=hold)
    holder.start()
    assert holder_ready.wait(2)
    dialog = MeasuredDialog(make_config(tmp_path), defer_tabs=True, prepare_cache_statistics=prepare)
    try:
        assert events == []
        dialog.show()
        assert wait_until(qapp, reading.is_set)
        assert events[:2] == [("paint", main_thread), ("snapshot", main_thread)]
        assert events[2][0] == "disk" and events[2][1] != main_thread
        assert dialog._built_tabs == {"viewer"}
        dialog.tabs.setCurrentIndex(1)
        assert dialog.cache_usage_label.text() == tr("取得中…")
        dialog.tabs.setCurrentIndex(6)
        assert "shortcuts" in dialog._built_tabs
        assert not unlock.is_set() and holder.is_alive()
        unlock.set()
        assert wait_until(qapp, lambda: "0件" in dialog.cache_usage_label.text())
    finally:
        unlock.set()
        holder.join(2)
        dialog._prepare_application_shutdown(wait_msecs=2000)
        provider.close()
        qapp.processEvents()


def test_cache_clear_failure_and_reopen_ignore_old_results(tmp_path, qapp):
    started, release_old, old_done = Event(), Event(), Event()
    first_token = []

    def old(token):
        first_token.append(token)
        started.set()
        release_old.wait(5)
        old_done.set()
        return 9999

    def failed(_token):
        raise OSError("unavailable")

    readers = iter((old, lambda _token: {"usage_bytes": 0, "entry_count": 0}, failed, lambda _token: 2048))
    config = make_config(tmp_path)

    def prepare():
        return next(readers)

    dialog = SettingsDialog(config, defer_tabs=True, prepare_cache_statistics=prepare)
    reopened = None
    try:
        dialog.show()
        dialog.tabs.setCurrentIndex(1)
        assert wait_until(qapp, started.is_set)
        dialog.request_cache_clear(confirm=False)
        assert dialog.cache_usage_label.text() == tr("削除処理を要求しました。")
        assert first_token[0].is_set()
        dialog.refresh_cache_usage()  # Browser's cache_cleared notification.
        assert wait_until(qapp, lambda: "0件" in dialog.cache_usage_label.text())
        dialog.refresh_cache_usage()
        assert wait_until(qapp, lambda: dialog.cache_usage_label.text() == tr("取得できません"))
        dialog.reject()
        reopened = SettingsDialog(config, defer_tabs=True, prepare_cache_statistics=prepare)
        reopened.show()
        assert wait_until(qapp, lambda: reopened._cache_usage_display[0] == reopened._format_bytes(2048))
        assert reopened._built_tabs == {"viewer"}
        reopened.tabs.setCurrentIndex(1)
        release_old.set()
        assert old_done.wait(2)
        qapp.processEvents()
        assert reopened.cache_usage_label.text() == reopened._format_bytes(2048)
    finally:
        release_old.set()
        if not dialog._probes_closed:
            dialog._prepare_application_shutdown(wait_msecs=2000)
        if reopened is not None:
            reopened._prepare_application_shutdown(wait_msecs=2000)
        qapp.processEvents()


def test_gui_snapshot_does_not_wait_for_first_thumbnail_to_read_disk_baseline(tmp_path, monkeypatch, qapp):
    path = tmp_path / "page.png"
    with Image.new("RGB", (32, 48), "gray") as image:
        image.save(path)
    item = BrowserItem(path.name, path, BrowserItemKind.IMAGE, path.stat().st_mtime)
    cache = ThumbnailDiskCache(tmp_path / "cache")
    provider = BrowserThumbnailProvider(disk_cache=cache, disk_cache_enabled=True)
    provider._session_disk_baseline_initialized = False
    reading, release, returned = Event(), Event(), Event()
    real_usage = cache.usage_bytes

    def wait_for_disk():
        reading.set()
        release.wait(3)
        returned.set()
        return real_usage()

    monkeypatch.setattr(cache, "usage_bytes", wait_for_disk)
    worker = Thread(target=provider._load_pipeline, args=(item, 180))
    worker.start()
    try:
        assert reading.wait(2)
        assert callable(provider.prepare_settings_cache_statistics())
        assert not returned.is_set()
    finally:
        release.set()
        worker.join(5)
        provider.close()
        qapp.processEvents()
