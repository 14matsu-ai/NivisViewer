"""Offscreen location changes, bounded generation and invalidation."""
import os
from threading import Event

import pytest
from PySide6.QtCore import QObject

from app.browser_generation_budget import BROWSER_GENERATION_BUDGET as budget
from app.browser_model import BrowserItemKind
from app.thumbnail_provider import BrowserThumbnailProvider
from app.thumbnail_render import ThumbnailRenderSpec
from app.thumbnail_disk_cache import ThumbnailDiskCache
from tests.test_application_controller import wait_until
from tests.test_browser_navigation_window import make_window, finish_scan
from tests.test_browser_thumbnail_ram_restore import wait_visible
from tests.test_thumbnail_provider import write_image, make_item
from tests.test_thumbnail_admission import pixels, source


def test_dynamic_admission_with_cancellation(tmp_path, qapp):
    providers = []
    starts = [Event() for _ in range(5)]
    gates = [Event() for _ in starts]
    viewers = [QObject(), QObject()]
    releases = []

    def submit(i):
        def load(*args):
            starts[i].set()
            gates[i].wait(10)
            return pixels()
        provider = BrowserThumbnailProvider(loader=load, disk_cache_enabled=False)
        providers.append(provider)
        assert provider.request(source(tmp_path / f"{i}.png"), 64)

    try:
        submit(0)
        submit(1)
        assert wait_until(qapp, lambda: starts[0].is_set() and starts[1].is_set())
        assert budget.active == 2
        assert providers[0]._pool.maxThreadCount() == 8
        releases.extend(budget.track_viewer(viewer) for viewer in viewers)
        submit(2)
        assert all(p._pool.maxThreadCount() == 1 for p in providers)
        assert wait_until(qapp, lambda: bool(providers[2]._waiting_generation))
        providers[2].begin_generation()
        gates[0].set()
        assert wait_until(qapp, lambda: budget.active == 1)
        releases[0]()
        releases[0]()
        submit(3)
        assert wait_until(qapp, lambda: bool(providers[3]._waiting_generation))
        assert not starts[3].is_set()
        gates[1].set()
        assert wait_until(qapp, starts[3].is_set)
        submit(4)
        assert wait_until(qapp, lambda: bool(providers[4]._waiting_generation))
        releases[1]()
        assert all(p._pool.maxThreadCount() == 8 for p in providers)
        assert wait_until(qapp, starts[4].is_set)
        assert budget.active == 2 and not starts[2].is_set()
    finally:
        for done in releases:
            done()
        for gate in gates:
            gate.set()
        for provider in providers:
            provider.close(5000)
    assert budget.active == budget.bytes == 0


@pytest.mark.parametrize("disk", [False, True])
def test_folder_ram_checks_cover_on_worker(tmp_path, qapp, disk):
    path = tmp_path / "book"
    cover = path / "a.png"
    write_image(cover, color="red")
    item = make_item(path, BrowserItemKind.FOLDER)
    spec = ThumbnailRenderSpec.from_settings(64, "square_1_1", "letterbox")
    cache = ThumbnailDiskCache(tmp_path / "cache") if disk else None
    provider = BrowserThumbnailProvider(disk_cache=cache, disk_cache_enabled=disk)
    try:
        def load():
            generation = provider.begin_generation()
            provider.change_location(snapshot=False)
            assert provider.restore_memory_thumbnail(item, spec, generation=generation) is None
            assert provider.request(item, spec)
            assert provider.wait_for_done(5000)
            qapp.processEvents()
            image, _ = provider.restore_memory_thumbnail(item, spec, generation=generation, displayed=False)
            return image.pixelColor(image.width() // 2, image.height() // 2)

        assert load().red() > 200
        if disk:
            provider.clear_memory_cache()
            assert load().red() > 200
            assert provider._stats["disk_hit"] == 1
        before = provider._stats.copy()
        assert load().red() > 200
        assert provider._stats["generated"] == before["generated"]
        assert provider._stats["disk_hit"] == before["disk_hit"]
        assert provider._stats["memory_hit"] > before["memory_hit"]
        write_image(cover, color="blue")
        assert load().blue() > 200
        provider.clear_memory_cache()
        assert not provider._folder_receipts
    finally:
        provider.close()
        if cache:
            cache.close()


def test_back_forward_reuses_only_current_revision(tmp_path, qapp):
    a, b = tmp_path / "a", tmp_path / "b"
    page = a / "same.bmp"
    write_image(page, color="red")
    write_image(b / "same.png", color="green")
    window = make_window(tmp_path, a, qapp)
    provider = window.thumbnail_provider
    try:
        def settle():
            finish_scan(window, qapp)
            wait_visible(window, qapp)
            item = window.item_model.item_at(0)
            image, _ = provider.restore_memory_thumbnail(item, window.thumbnail_render_spec,
                                                          generation=window._generation, displayed=False)
            return image

        first = settle()
        assert window.navigate_to(b)
        second = settle()
        before = provider._stats.copy()
        assert window.go_back()
        assert settle().cacheKey() == first.cacheKey()
        assert window.go_forward()
        assert settle().cacheKey() == second.cacheKey()
        for stat in ("disk_hit", "generated"):
            assert provider._stats[stat] == before[stat]
        replacement = tmp_path / "other.bmp"
        write_image(replacement, color="blue")
        previous = page.stat()
        os.utime(replacement, ns=(previous.st_atime_ns, previous.st_mtime_ns))
        assert replacement.stat().st_size == previous.st_size
        os.replace(replacement, page)
        assert window.go_back()
        updated = settle()
        assert updated.cacheKey() != first.cacheKey()
        assert updated.pixelColor(updated.width() // 2, updated.height() // 2).blue() > 200
        provider.invalidate_transfers([a])
        assert not provider.has_memory_thumbnail(window.item_model.item_at(0), window.thumbnail_render_spec)
        assert provider.memory_cache_bytes <= provider.memory_cache_limit_bytes
    finally:
        window.close()
        qapp.processEvents()


def test_reservation_issued_before_viewer_does_not_start(qapp):
    from app.browser_generation_budget import GenerationAdmissionDeferred
    local = type(budget)()
    assert local.try_reserve(1)
    assert local.try_reserve(1)
    viewer = QObject()
    release = local.track_viewer(viewer)
    with pytest.raises(GenerationAdmissionDeferred):
        with local.hold(None, Event(), cost=1, reserved=True):
            pytest.fail("surplus reservation started")
    assert local.active == local.bytes == 1
    local.release(1)
    release()
    assert local.active == local.bytes == 0


def test_location_pressure_evicts_oldest_and_releases_all(tmp_path, qapp):
    from app.thumbnail_provider import ThumbnailLoadResult
    provider = BrowserThumbnailProvider(cache_capacity=2, disk_cache_enabled=False)
    provider.enable_retained_display()
    provider.configure_browser_memory(mode="128", limit_bytes=1024*1024, desired_bytes=1024*1024,
                                      group_capacity_bytes=1024*1024, reason="test")
    try:
        items = [source(tmp_path / f"page-{index}.png") for index in range(3)]
        for item in items:
            generation = provider.begin_generation()
            provider.change_location(snapshot=False)
            provider.set_cache_retention_priorities([(item.path, item.thumbnail_revision, 0)])
            provider._consume_thumbnail_finished(str(item.path), generation, 64,
                                                item.thumbnail_revision, ThumbnailLoadResult(pixels()))
        assert not provider.has_memory_thumbnail(items[0], 64)
        assert provider.has_memory_thumbnail(items[2], 64)
        provider.configure_browser_memory(mode="128", limit_bytes=0, desired_bytes=1024*1024,
                                          group_capacity_bytes=1024*1024, reason="test")
        assert not provider._cache and provider.memory_cache_bytes == 0
    finally:
        provider.close()


def test_clear_fences_revisit_even_with_queued_delivery(tmp_path, qapp):
    folder = tmp_path / "images"
    write_image(folder / "page.png")
    window = make_window(tmp_path, folder, qapp)
    try:
        wait_visible(window, qapp)
        provider = window.thumbnail_provider
        old = window._generation
        item = window.item_model.item_at(0)
        spec = window.thumbnail_render_spec
        image, count = provider.restore_memory_thumbnail(item, spec, generation=old)
        provider.clear_all_caches_async()
        assert wait_until(qapp, lambda: window._generation != old)
        provider._emit_memory_hit(str(item.path), old, image, count, item.thumbnail_revision)
        wait_visible(window, qapp)
        fresh, _ = provider.restore_memory_thumbnail(item, spec, generation=window._generation)
        assert fresh.cacheKey() != image.cacheKey()
    finally:
        window.close()
        qapp.processEvents()


def test_real_viewer_close_releases_only_last_limit(tmp_path, qapp):
    from tests.test_application_controller import make_controller, close_controller
    controller = make_controller(tmp_path, qapp)
    folder = tmp_path / "empty"
    folder.mkdir()
    controller.config.set("last_browser_path", str(folder))
    before = len(budget._viewers)
    try:
        controller.create_browser_window()
        for _ in range(2):
            first = controller.create_viewer_window()
            second = controller.create_viewer_window()
            assert len(budget._viewers) == before + 2
            controller.close_viewer_window(first)
            assert wait_until(qapp, lambda: len(budget._viewers) == before + 1)
            controller.close_viewer_window(second)
            assert wait_until(qapp, lambda: len(budget._viewers) == before)
    finally:
        close_controller(controller, qapp)
