"""A retained listing is displayable while its asynchronous scan is pending."""
from functools import wraps
import os
import zipfile
from threading import Event, get_ident

import pytest
from PySide6.QtCore import QObject, QEvent

from app import browser_scanner
from tests.test_application_controller import wait_until
from tests.test_browser_navigation_window import make_window, finish_scan
from tests.test_browser_thumbnail_ram_restore import wait_visible
from tests.test_thumbnail_provider import write_image


def hold_reconciliation(monkeypatch, folder, release):
    entered = Event()
    original = browser_scanner.scan_directory

    def scan(request, *args, **kwargs):
        if request.path == str(folder):
            entered.set()
            assert release.wait(12)
        return original(request, *args, **kwargs)

    monkeypatch.setattr(browser_scanner, "scan_directory", scan)
    return entered


def image(window, path):
    model = window.item_model
    return model._thumbnail_images.get(model._key(path))


def blue(window, path):
    pixels = image(window, path)
    return pixels is not None and pixels.pixelColor(pixels.width()//2, pixels.height()//2).blue() > 200


@pytest.mark.parametrize("navigation", ["back", "forward", "parent", "direct"])
def test_first_paint_precedes_reconcile_and_cover_refresh(tmp_path, qapp, monkeypatch, navigation):
    a = tmp_path / "books"
    folder = a / "folder"
    cover = folder / "cover.png"
    page = a / "page.bmp"
    archive = a / "book.zip"
    deleted = a / "deleted.png"
    for path in (cover, page, deleted):
        write_image(path, color="red")
    with zipfile.ZipFile(archive, "w") as book:
        book.write(page, "page.bmp")
    b = folder if navigation == "parent" else tmp_path / "away"
    b.mkdir(exist_ok=True)
    release = Event()
    window = make_window(tmp_path, b if navigation == "forward" else a, qapp)
    provider = window.thumbnail_provider
    window.resize(1050, 640)
    paths = (folder, page, archive, deleted)

    def keys():
        return tuple(image(window, path).cacheKey() if image(window, path) else None for path in paths)

    paints = []

    class Paint(QObject):
        def eventFilter(self, obj, event):
            if event.type() == QEvent.Type.Paint and window.current_path == a:
                paints.append(keys())
            return False

    observer = Paint()
    try:
        if navigation == "forward":
            assert window.navigate_to(a)
            finish_scan(window, qapp)
        wait_visible(window, qapp)
        original = keys()
        assert all(original)
        assert window.go_back() if navigation == "forward" else window.navigate_to(b)
        finish_scan(window, qapp)
        entered = hold_reconciliation(monkeypatch, a, release)
        window.list_view.viewport().installEventFilter(observer)
        gui = get_ident()
        threads = []
        probe = provider._snapshot_probe

        @wraps(probe)
        def checked(*args, **kwargs):
            threads.append(get_ident())
            return probe(*args, **kwargs)

        monkeypatch.setattr(provider, "_snapshot_probe", checked)
        if navigation == "back":
            assert window.go_back()
        elif navigation == "forward":
            assert window.go_forward()
        elif navigation == "parent":
            assert window.go_up()
        else:
            assert window.navigate_to(a)
        assert wait_until(qapp, lambda: entered.is_set() and paints and len(threads) >= 4)
        assert paints[0] == original
        assert gui not in threads
        assert wait_until(qapp, lambda: not provider.pending_count)
        assert keys() == original
        old = page.stat()
        replacement = tmp_path / "replacement.bmp"
        write_image(replacement, color="blue")
        os.utime(replacement, ns=(old.st_atime_ns, old.st_mtime_ns))
        os.replace(replacement, page)
        parent_stat = folder.stat()
        write_image(cover, color="blue")
        os.utime(folder, ns=(parent_stat.st_atime_ns, parent_stat.st_mtime_ns))
        deleted.unlink()
        added = a / "added.png"
        write_image(added, color="blue")
        release.set()
        finish_scan(window, qapp)
        assert wait_until(qapp, lambda: all(blue(window, path) for path in (page, folder, added)), timeout=5)
        assert window.item_model.row_for_path(deleted) < 0
        assert image(window, deleted) is None
        assert image(window, archive).cacheKey() == original[2]
    finally:
        release.set()
        window.close()
        qapp.processEvents()


def test_scrolled_unretained_images_load_before_reconcile(tmp_path, qapp, monkeypatch):
    a, b = tmp_path / "a", tmp_path / "b"
    b.mkdir()
    for i in range(64):
        write_image(a / f"{i:03d}.png", color="blue")
    window = make_window(tmp_path, a, qapp)
    release = Event()
    try:
        wait_visible(window, qapp)
        assert window.navigate_to(b)
        finish_scan(window, qapp)
        provider = window.thumbnail_provider
        provider.clear_memory_cache()
        entered = hold_reconciliation(monkeypatch, a, release)
        assert window.go_back()
        assert wait_until(qapp, entered.is_set)
        assert wait_until(qapp, lambda: blue(window, a / "000.png"), timeout=4)
        bar = window.list_view.verticalScrollBar()
        bar.setValue(bar.maximum())
        assert wait_until(qapp, lambda: blue(window, a / "063.png"), timeout=4)
        assert window._snapshot_reconcile_pending
        release.set()
        finish_scan(window, qapp)
        assert not provider._listing_pending
    finally:
        release.set()
        window.close()
        qapp.processEvents()


@pytest.mark.parametrize("status", ["error", "cancelled", "rejected"])
def test_snapshot_refresh_interruption_does_not_block_requests(tmp_path, qapp, monkeypatch, status):
    a, b = tmp_path / "a", tmp_path / "b"
    b.mkdir()
    page = a / "page.png"
    write_image(page, color="blue")
    window = make_window(tmp_path, a, qapp)
    try:
        wait_visible(window, qapp)
        assert window.navigate_to(b)
        finish_scan(window, qapp)
        provider = window.thumbnail_provider
        provider.clear_memory_cache()

        def stop(request, *_):
            if status == "error":
                return browser_scanner.BrowserScanError(
                    request.path, request.generation, browser_scanner.BrowserScanStatus.IO_ERROR, "test")
            return browser_scanner.BrowserScanCompleted(request.path, request.generation, 0, cancelled=True)

        if status == "rejected":
            monkeypatch.setattr(window.scanner, "start", lambda _: False)
        else:
            monkeypatch.setattr(browser_scanner, "scan_directory", stop)
        assert window.go_back()
        assert wait_until(qapp, lambda: not window._snapshot_reconcile_pending)
        assert not provider._listing_pending
        assert wait_until(qapp, lambda: blue(window, page))
    finally:
        window.close()
        qapp.processEvents()


def test_old_visible_probe_cannot_publish_over_replacement(tmp_path, qapp, monkeypatch):
    a, b = tmp_path / "books", tmp_path / "away"
    b.mkdir()
    page = a / "page.bmp"
    write_image(page, color="red")
    window = make_window(tmp_path, a, qapp)
    release, release_probe, probed = Event(), Event(), Event()
    try:
        wait_visible(window, qapp)
        assert window.navigate_to(b)
        finish_scan(window, qapp)
        provider = window.thumbnail_provider
        probe = provider._snapshot_probe

        @wraps(probe)
        def delayed(*args, **kwargs):
            result = probe(*args, **kwargs)
            if result.verified_memory:
                probed.set()
                assert release_probe.wait(10)
            return result

        monkeypatch.setattr(provider, "_snapshot_probe", delayed)
        entered = hold_reconciliation(monkeypatch, a, release)
        assert window.go_back()
        assert wait_until(qapp, lambda: entered.is_set() and probed.is_set())
        old = page.stat()
        other = tmp_path / "replacement.bmp"
        write_image(other, color="blue")
        os.utime(other, ns=(old.st_atime_ns, old.st_mtime_ns))
        os.replace(other, page)
        release.set()
        finish_scan(window, qapp)
        assert image(window, page) is None
        delivered = []
        provider.thumbnail_ready.connect(lambda path, generation, pixels:
            delivered.append(pixels.pixelColor(pixels.width()//2, pixels.height()//2).blue()))
        release_probe.set()
        assert wait_until(qapp, lambda: blue(window, page), timeout=5)
        assert delivered and min(delivered) > 200
    finally:
        release.set()
        release_probe.set()
        window.close()
        qapp.processEvents()


def test_leaving_during_reconciliation_does_not_adopt_old_results(tmp_path, qapp, monkeypatch):
    first, second = tmp_path / "first", tmp_path / "second"
    write_image(first / "page.png", color="red")
    write_image(second / "page.png", color="blue")
    window = make_window(tmp_path, first, qapp)
    release = Event()
    try:
        wait_visible(window, qapp)
        assert window.navigate_to(second)
        finish_scan(window, qapp)
        wait_visible(window, qapp)
        entered = hold_reconciliation(monkeypatch, first, release)
        assert window.go_back()
        assert wait_until(qapp, entered.is_set)
        assert window.go_forward()
        assert wait_until(qapp, lambda: blue(window, second / "page.png"))
        release.set()
        finish_scan(window, qapp)
        assert window.current_path == second
        assert not window.thumbnail_provider._listing_pending
        assert blue(window, second / "page.png")
        assert image(window, first / "page.png") is None
    finally:
        release.set()
        window.close()
        qapp.processEvents()
