"""Bounded thumbnail work can recover without another user input."""
from threading import Event
from types import SimpleNamespace

import pytest
from PySide6.QtCore import QObject, QThreadPool
from PySide6.QtTest import QSignalSpy

from app.browser_generation_budget import BrowserGenerationBudget, BROWSER_GENERATION_BUDGET
from app.thumbnail_provider import BrowserThumbnailProvider
from app.thumbnail_render import ThumbnailRenderSpec
from app.thumbnail_disk_cache import ThumbnailDiskCache
from tests.test_application_controller import wait_until
from tests.test_browser_navigation_window import make_window
from tests.test_thumbnail_admission import source


def test_limits_follow_last_active_owner(qapp):
    budget = BrowserGenerationBudget()
    budget.snapshot_reader = lambda: SimpleNamespace(available_physical_bytes=16 * 1024**3)
    pool = QThreadPool()
    budget.register_pool(pool)
    a, b, viewer = QObject(), QObject(), QObject()
    scroll_a, scroll_b = budget.bind_scroll(a), budget.bind_scroll(b)
    assert pool.maxThreadCount() == 8
    assert all(budget.try_reserve(1) for _ in range(8))
    assert not budget.try_reserve(1)
    scroll_a(True)
    scroll_a(True)
    scroll_b(True)
    scroll_a(False)
    assert pool.maxThreadCount() == 2
    for _ in range(7):
        budget.release(1)
    assert budget.try_reserve(1) and not budget.try_reserve(1)
    done = budget.track_viewer(viewer)
    budget.release(1)
    assert pool.maxThreadCount() == 1 and not budget.try_reserve(1)
    done()
    assert pool.maxThreadCount() == 2
    scroll_b(False)
    budget.release(1)
    assert pool.maxThreadCount() == 8 and budget.bytes == budget.active == 0


def test_slow_scroll_and_shutdown_release(tmp_path, qapp):
    folder = tmp_path / "folder"
    folder.mkdir()
    window = make_window(tmp_path, folder, qapp)
    pool = window.thumbnail_provider._pool
    try:
        window._on_list_scrolled(window._last_scroll_value + 1)
        assert not window._fast_scrolling and pool.maxThreadCount() == 2
        assert wait_until(qapp, lambda: pool.maxThreadCount() == 8)
        window._on_list_scrolled(window._last_scroll_value + 1)
        assert pool.maxThreadCount() == 2
    finally:
        window.close()
        qapp.processEvents()
    assert BROWSER_GENERATION_BUDGET._limit() == 8


@pytest.mark.parametrize("handoff", [False, True])
@pytest.mark.parametrize("navigate", [False, True])
def test_refusal_queues_one_current_viewport_pass(tmp_path, qapp, monkeypatch, handoff, navigate):
    item = source(tmp_path / "page.png")
    cache = ThumbnailDiskCache(tmp_path / "cache")
    provider = BrowserThumbnailProvider(disk_cache=cache)
    spec = ThumbnailRenderSpec.from_settings(64, "square_1_1", "letterbox")
    generation = provider.begin_generation()
    collect = provider._collect_owned_workers
    resumed = QSignalSpy(provider.scheduling_resumed)
    ready = QSignalSpy(provider.thumbnail_ready)
    try:
        # Simulate an occupied native pool while either the initial read
        # or its real disk-miss handoff is trying to acquire ownership.
        with monkeypatch.context() as patch:
            patch.setattr(provider, "_collect_owned_workers", lambda: None)
            if handoff:
                assert provider.request(item, spec)
            provider._owned_workers.update(object() for _ in range(256-len(provider._owned_workers)))
            if not handoff:
                for _ in range(3):
                    assert not provider.request(item, spec)
            assert wait_until(qapp, lambda: provider._retry_visible_on_capacity)
            assert len(provider._owned_workers) == 256
            if navigate:
                provider.begin_generation()
        provider.scheduling_resumed.connect(lambda: provider.request(item, spec))
        collect()
        assert provider.wait_for_done(5000)
        qapp.processEvents()
        if not navigate:
            assert wait_until(qapp, lambda: ready.count() == 1)
        collect()
        qapp.processEvents()
        assert resumed.count() == ready.count() == int(not navigate)
        assert provider._stats["generated"] == int(not navigate)
    finally:
        provider.close(5000)


@pytest.mark.parametrize("action", ["drain", "navigate", "close"])
def test_slow_saves_cannot_evict_displayed_images(tmp_path, qapp, monkeypatch, action):
    cache = ThumbnailDiskCache(tmp_path / "cache")
    entered, release = Event(), Event()
    put = cache.put

    def blocked(*args, **kwargs):
        entered.set()
        assert release.wait(10)
        return put(*args, **kwargs)

    monkeypatch.setattr(cache, "put", blocked)
    provider = BrowserThumbnailProvider(disk_cache=cache)
    provider.enable_retained_display()
    provider._save_queue_max_items = 1
    provider._deferred_save_max_items = 1
    provider._retry_save_max_items = 1
    spec = ThumbnailRenderSpec.from_settings(64, "square_1_1", "letterbox")
    items = [source(tmp_path / f"{i}.png") for i in range(5)]
    released = QSignalSpy(provider.memory_image_released)
    settled = QSignalSpy(provider.work_settled)
    try:
        for i, item in enumerate(items):
            assert provider.request(item, spec)
            assert wait_until(qapp, lambda: provider.has_memory_thumbnail(item, spec))
            if i == 0:
                assert entered.wait(1)
        assert len(provider._deferred_save_queue) == len(provider._retry_save_queue) == 1
        assert len(provider._resident_saves) == 2
        assert released.count() == 0 and settled.count() == 5
        for item in items:
            assert not provider.request(item, spec)
        if action == "navigate":
            provider.begin_generation()
            provider.change_location(snapshot=False)
        elif action == "close":
            provider.close(0)
        release.set()
        assert provider.wait_for_done(5000)
        qapp.processEvents()
        assert not provider._resident_saves and not provider._save_drain_active
        assert provider._stats["generated"] == 5
        if action != "close":
            assert provider._stats["disk_saved"] == 5
            assert released.count() == 0
    finally:
        release.set()
        provider.close(5000)


def test_completed_submissions_retire_while_one_run_remains_blocked(tmp_path, qapp, monkeypatch):
    import time
    import shiboken6
    from tests.test_thumbnail_admission import pixels

    # Let Python worker threads run between GUI deliveries even when Qt's
    # test wait holds the GIL. Keep physical-memory sampling deterministic.
    monkeypatch.setattr(BROWSER_GENERATION_BUDGET, "snapshot_reader",
                        lambda: SimpleNamespace(available_physical_bytes=16 * 1024**3))

    def pump_until(predicate):
        deadline = time.monotonic() + 4
        while not predicate() and time.monotonic() < deadline:
            qapp.processEvents()
            time.sleep(.002)
        assert predicate()

    item = source(tmp_path / "long.png")
    entered, release = Event(), Event()

    def load(_item, size, *_args):
        if size == 16:
            entered.set()
            assert release.wait(12)
        return pixels()

    provider = BrowserThumbnailProvider(loader=load, max_workers=2, disk_cache_enabled=False)
    rejected = QSignalSpy(provider.submission_rejected)
    ready = QSignalSpy(provider.thumbnail_ready)
    try:
        provider.begin_generation()
        assert provider.request(item, 16)
        assert entered.wait(2)
        slow = next(iter(provider._owned_workers))
        for batch in range(6):
            for offset in range(64):
                assert provider.request(item, 17 + batch * 64 + offset)
            pump_until(lambda: ready.count() == (batch + 1) * 64)
            pump_until(lambda: provider._owned_workers == {slow})
            assert shiboken6.isValid(slow.pool_run)
        assert rejected.count() == 0
        provider.begin_generation()
        release.set()
        assert wait_until(qapp, lambda: not provider._owned_workers)
        assert ready.count() == 384
        assert not shiboken6.isValid(slow.pool_run)
    finally:
        release.set()
        provider.close(5000)


def test_selected_book_standby_does_not_throttle_browser(tmp_path, qapp):
    from tests.test_application_controller import make_controller, close_controller, finish_viewer_open
    from tests.test_browser_book_preparation import make_book

    controller = make_controller(tmp_path, qapp)
    folder = tmp_path / "books"
    folder.mkdir()
    item = make_book(folder)
    controller.config.set("last_browser_path", str(folder))
    pool = controller.image_work_coordinator._browser_generation_pool

    def limits():
        return BROWSER_GENERATION_BUDGET._limit(), pool.maxThreadCount()

    try:
        browser = controller.create_browser_window()
        browser.show()
        assert wait_until(qapp, lambda: browser.item_model.row_for_path(item.path) >= 0)
        browser.select_path(item.path)
        for _ in range(2):
            assert wait_until(qapp, lambda: controller.book_preparation.ready, timeout=5)
            standby = controller._standby_viewer
            assert not controller.viewer_windows and not standby.isVisible()
            assert limits() == (8, 8)
            browser._on_list_scrolled(browser._last_scroll_value + 1)
            assert limits() == (2, 2)
            browser.open_item(browser.list_view.currentIndex())
            assert controller.get_active_viewer() is standby
            assert limits() == (1, 1)
            finish_viewer_open(qapp, standby)
            standby.close()
            assert wait_until(qapp, lambda: not controller.viewer_windows)
            assert wait_until(qapp, lambda: limits() == (8, 8))
    finally:
        close_controller(controller, qapp)


def test_taken_runs_release_native_references_during_repeated_cancel(tmp_path, qapp):
    import weakref
    from tests.test_thumbnail_admission import pixels

    item = source(tmp_path / "cancel.png")
    entered, release = Event(), Event()

    def load(*args):
        entered.set()
        release.wait(10)
        return pixels()

    provider = BrowserThumbnailProvider(max_workers=1, disk_cache_enabled=False, loader=load)
    ready = QSignalSpy(provider.thumbnail_ready)
    try:
        provider.begin_generation()
        assert provider.request(item, 16) and entered.wait(2)
        slow = next(iter(provider._owned_workers))
        for _ in range(8):
            for size in range(17, 81):
                assert provider.request(item, size)
            taken = [weakref.ref(w.pool_run) for w in provider._owned_workers if w is not slow]
            provider.begin_generation()
            provider._collect_owned_workers()
            assert provider._owned_workers == {slow}
            assert all(run() is None for run in taken)
        provider.close(wait_msecs=0)
        assert provider._owned_workers == {slow}
        release.set()
        assert wait_until(qapp, lambda: not provider._owned_workers)
        assert ready.count() == 0
    finally:
        release.set()
        provider.wait_for_done(5000)
        provider.close(5000)
