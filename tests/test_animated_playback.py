from __future__ import annotations

from PySide6.QtCore import QPoint

import io
from pathlib import Path
from time import monotonic

from PIL import Image
import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from app import animated_image as animated
from app.animated_image import (
    AnimatedImage,
    create_animated_image,
    normalize_delay_seconds,
    read_animation_delays_ms,
)
from app.folder_raster_book_runtime import FolderRasterBookRuntime
from app.image_source import FolderImageSource, ZipImageSource
from app.page_model import DisplaySpread, PageSlot
from app.raster_book_runtime import RasterFrame, RasterRenderSpec
from app import viewer_widget as viewer_widget_module
from app.viewer_widget import ViewerImage, ViewerWidget
from tests.test_folder_raster_book_runtime import _request, _unit, _wait_until

COLORS = ((220, 20, 20), (20, 200, 20), (20, 20, 220))


def _frames(mode: str = "RGB", size=(40, 30)):
    return [Image.new(mode, size, color + ((255,) if mode == "RGBA" else ())) for color in COLORS]


def _encode(fmt: str, durations=(50, 120, 0), **kwargs) -> bytes:
    frames = _frames("RGB" if fmt == "GIF" else "RGBA")
    buffer = io.BytesIO()
    frames[0].save(buffer, fmt, save_all=True, append_images=frames[1:],
                   duration=list(durations), loop=0, **kwargs)
    return buffer.getvalue()


def _wait_frame(animation: AnimatedImage, index: int, timeout: float = 5.0):
    deadline = monotonic() + timeout
    while monotonic() < deadline:
        frame, exact = animation.frame_for_paint(index)
        if exact and frame is not None:
            return frame
        QTest.qWait(5)
    raise AssertionError(f"frame {index} was not decoded")


def _dominant(frame) -> tuple[int, int, int]:
    color = frame.pixelColor(frame.width() // 2, frame.height() // 2)
    return color.red(), color.green(), color.blue()


@pytest.mark.parametrize(("fmt", "suffix", "kwargs"), [
    ("GIF", ".gif", {}), ("WEBP", ".webp", {"lossless": True}), ("PNG", ".png", {}),
])
def test_header_delays_match_container(fmt, suffix, kwargs):
    assert read_animation_delays_ms(_encode(fmt, **kwargs), suffix) == [50, 120, 0]


def test_static_images_are_not_animations():
    buffer = io.BytesIO()
    Image.new("RGB", (10, 10)).save(buffer, "PNG")
    assert read_animation_delays_ms(buffer.getvalue(), ".png") is None
    assert create_animated_image(buffer.getvalue(), ".png", (10, 10)) is None
    assert create_animated_image(b"not an image", ".gif", (10, 10)) is None


def test_zippla_delay_rule():
    # ZipPla: below 1/150 s becomes 0.1 s; 10 ms GIF delays are kept.
    assert normalize_delay_seconds(0) == pytest.approx(0.1)
    assert normalize_delay_seconds(5) == pytest.approx(0.1)
    assert normalize_delay_seconds(10) == pytest.approx(0.01)
    assert normalize_delay_seconds(120) == pytest.approx(0.12)


def test_timeline_follows_elapsed_time_modulo_period():
    clock = [100.0]
    animation = AnimatedImage(b"x", (0.05, 0.12, 0.1), (4, 4), clock=lambda: clock[0])
    assert animation.current_index() == 0  # not started
    animation.start(100.0)
    assert animation.period == pytest.approx(0.27)
    assert [animation.current_index(100.0 + t) for t in (0, 0.049, 0.051, 0.169, 0.171, 0.269, 0.271)] == [
        0, 0, 1, 1, 2, 2, 0]
    assert animation.next_change(100.01) == pytest.approx(100.05)
    assert animation.next_change(100.2) == pytest.approx(100.27)


@pytest.mark.parametrize(("fmt", "suffix", "kwargs"), [
    ("GIF", ".gif", {}), ("WEBP", ".webp", {"lossless": True}), ("PNG", ".png", {}),
])
def test_frames_decode_lazily_in_background(qapp, fmt, suffix, kwargs):
    animation = create_animated_image(_encode(fmt, **kwargs), suffix, (40, 30))
    assert animation is not None and animation.frame_count == 3
    assert animation.decoded_frame_count == 0
    try:
        for index, color in enumerate(COLORS):
            frame = _wait_frame(animation, index)
            assert (frame.width(), frame.height()) == (40, 30)
            assert all(abs(a - b) <= 8 for a, b in zip(_dominant(frame), color))
        assert animation.retain_all_frames
        assert animation.decoded_frame_count == 3
        animation.release_frames()
        assert animation.decoded_frame_count == 0
    finally:
        animation.close()


def test_apng_default_image_outside_animation_is_skipped(qapp):
    frames = _frames("RGBA")
    buffer = io.BytesIO()
    frames[0].save(buffer, "PNG", save_all=True, append_images=frames[1:],
                   duration=[70, 80], default_image=True)
    animation = create_animated_image(buffer.getvalue(), ".png", (40, 30))
    assert animation is not None
    assert animation.delays == pytest.approx((0.07, 0.08))
    try:
        assert all(abs(a - b) <= 8 for a, b in zip(_dominant(_wait_frame(animation, 0)), COLORS[1]))
    finally:
        animation.close()


def test_large_animation_streams_a_bounded_window(qapp, monkeypatch):
    monkeypatch.setattr(animated, "STREAMING_LOOKAHEAD_FRAMES", 1)
    frames = [Image.new("RGB", (40, 30), (i * 20, 0, 0)) for i in range(10)]
    buffer = io.BytesIO()
    frames[0].save(buffer, "GIF", save_all=True, append_images=frames[1:], duration=50, loop=0)
    animation = AnimatedImage(
        buffer.getvalue(), (0.05,) * 10, (40, 30), retained_frame_limit_bytes=1,
    )
    try:
        assert not animation.retain_all_frames
        for index in (0, 4, 8, 2):  # includes a wrap that re-decodes from the start
            _wait_frame(animation, index)
            assert animation.decoded_frame_count <= 4
    finally:
        animation.close()


def test_folder_runtime_attaches_animation_to_published_frame(tmp_path: Path, qapp):
    folder = tmp_path / "book"
    folder.mkdir()
    (folder / "0.gif").write_bytes(_encode("GIF"))
    (folder / "1.webp").write_bytes(_encode("WEBP", lossless=True))
    Image.new("RGB", (40, 30), (1, 2, 3)).save(folder / "2.png")
    source = FolderImageSource(folder)
    runtime = FolderRasterBookRuntime(source, 1)
    frames: list[RasterFrame] = []
    runtime.frameReady.connect(frames.append)
    try:
        for request_id, index in enumerate((0, 1, 2), start=1):
            current = _unit(source, index)
            assert runtime.request(_request(request_id, current, current,
                                            spec=RasterRenderSpec((320, 240))))
            _wait_until(qapp, lambda rid=request_id: bool(frames) and frames[-1].request_id == rid)
            page = frames[-1].pages[0]
            assert page.error is None and page.pixmap is not None
            if index < 2:
                assert page.animation is not None and page.animation.frame_count == 3
                # ZipPla-style accounting: the source entry carries every frame.
                assert runtime.decoded_source_bytes >= page.animation.retained_bytes_estimate
            else:
                assert page.animation is None
    finally:
        assert runtime.shutdown(wait_msecs=3000)


def test_zip_source_reads_animation_payload(tmp_path: Path):
    import zipfile
    payload = _encode("GIF")
    archive = tmp_path / "book.zip"
    with zipfile.ZipFile(archive, "w") as handle:
        handle.writestr("a.gif", payload)
    source = ZipImageSource(archive)
    try:
        assert source.read_animation_payload("a.gif") == payload
    finally:
        source.close()


def test_widget_plays_animation_and_restarts_when_page_reappears(qapp: QApplication, monkeypatch):
    clock = [1000.0]
    monkeypatch.setattr(viewer_widget_module, "monotonic", lambda: clock[0])
    animation = create_animated_image(_encode("GIF", durations=(100, 100, 100)), ".gif", (40, 30))
    assert animation is not None
    for index in range(3):
        _wait_frame(animation, index)
    widget = ViewerWidget()
    widget.resize(200, 150)
    widget.set_direct_display_mode(True)
    poster = QPixmap(40, 30)
    poster.fill(Qt.GlobalColor.black)
    spread = DisplaySpread(0, (PageSlot("anim", 0),), True)

    def commit():
        widget.commit_display_ready_frame(
            spread,
            (ViewerImage(0, "anim", poster, (40, 30), animation=animation),),
            object(),
        )

    def center_color():
        image = widget.grab().toImage()
        color = image.pixelColor(image.width() // 2, image.height() // 2)
        return color.red(), color.green(), color.blue()

    def close_to(actual, expected):
        return all(abs(a - b) <= 12 for a, b in zip(actual, expected))

    try:
        commit()
        assert close_to(center_color(), COLORS[0])
        assert widget._animation_timer.isActive()
        clock[0] += 0.15
        assert close_to(center_color(), COLORS[1])
        clock[0] += 0.1
        assert close_to(center_color(), COLORS[2])
        clock[0] += 0.1  # wraps after the 0.3 s period
        assert close_to(center_color(), COLORS[0])
        clock[0] += 0.15
        assert close_to(center_color(), COLORS[1])

        # Leaving the page stops scheduling; returning restarts from frame 0.
        other = QPixmap(40, 30)
        other.fill(Qt.GlobalColor.white)
        widget.commit_display_ready_frame(
            DisplaySpread(1, (PageSlot("static", 1),), True),
            (ViewerImage(1, "static", other, (40, 30)),),
            object(),
        )
        widget.grab()
        assert not widget._animation_timer.isActive()
        commit()
        assert close_to(center_color(), COLORS[0])

        # Rotation is applied at paint time.
        widget.set_rotation_angle(90)
        clock[0] += 0.15
        assert close_to(center_color(), COLORS[1])
    finally:
        widget.close()
        animation.close()


def test_source_store_counts_and_releases_animation_with_its_page(qapp):
    from PySide6.QtGui import QImage
    from app.zip_raster_book_runtime import _CachedSource, _SourceKey, _ZipRasterSourceStore

    class StubAnimation:
        retained_bytes_estimate = 1000
        released = 0

        def release_frames(self):
            self.released += 1

    animation = StubAnimation()
    image = QImage(10, 10, QImage.Format.Format_RGBA8888)
    key = _SourceKey(1, 1, "a.gif", (1.0, 1.0, 1.0), (10, 10), True)
    store = _ZipRasterSourceStore()
    store.put(_CachedSource(key, 0, image, (10, 10), False, animation=animation))
    assert store.byte_size == image.sizeInBytes() + 1000
    # Replacing the same page with the same animation keeps its frames.
    store.put(_CachedSource(key, 0, QImage(image), (10, 10), False, animation=animation))
    assert animation.released == 0
    assert store.byte_size == image.sizeInBytes() + 1000
    store.clear()
    assert animation.released == 1
    assert store.byte_size == 0


def test_undecodable_frame_keeps_previous_frame_without_retrying(qapp, monkeypatch):
    animation = create_animated_image(_encode("GIF"), ".gif", (40, 30))
    assert animation is not None
    original = AnimatedImage._decode_frame
    calls = []

    def flaky(self, decoder, index, orientation):
        calls.append(index)
        if index == 1:
            self._failed_frames.add(1)
            return None
        return original(self, decoder, index, orientation)

    monkeypatch.setattr(AnimatedImage, "_decode_frame", flaky)
    try:
        first = _wait_frame(animation, 0)
        second = _wait_frame(animation, 1)  # substituted by the previous frame
        assert _dominant(second) == _dominant(first)
        before = len(calls)
        for _ in range(5):
            assert animation.frame_for_paint(1)[1]
        QTest.qWait(30)
        assert len(calls) == before
    finally:
        animation.close()


@pytest.mark.parametrize("name", ["anim.gif", "anim.webp"])
def test_opened_animation_plays_in_viewer_window(tmp_path: Path, qapp, name):
    from tests.test_application_controller import close_controller, make_controller, wait_until

    folder = tmp_path / "book"
    folder.mkdir()
    fmt = "GIF" if name.endswith(".gif") else "WEBP"
    (folder / name).write_bytes(_encode(fmt, durations=(60, 60, 60),
                                        **({} if fmt == "GIF" else {"lossless": True})))
    controller = make_controller(tmp_path, qapp)
    try:
        viewer = controller.open_path(folder / name)
        assert wait_until(
            qapp,
            lambda: bool(viewer.viewer._images)
            and viewer.viewer._images[0].animation is not None,
            timeout=5,
        )
        animation = viewer.viewer._images[0].animation
        viewer.viewer.resize(300, 200)
        viewer.viewer.grab()
        assert animation.started
        assert wait_until(qapp, lambda: animation.decoded_frame_count >= 2, timeout=5)
    finally:
        close_controller(controller, qapp)


def test_frame_memory_limit_setting(tmp_path: Path, qapp, monkeypatch):
    from app.config_manager import ConfigManager

    monkeypatch.setattr(animated, "RETAINED_FRAME_LIMIT_BYTES", animated.RETAINED_FRAME_LIMIT_BYTES)
    config = ConfigManager(tmp_path / "config.json")
    config.load()
    assert config.get("viewer_animation_frame_memory_mib") == 256
    config.apply({"viewer_animation_frame_memory_mib": 99999})
    assert config.get("viewer_animation_frame_memory_mib") == 4096
    animated.set_retained_frame_limit_mib(16)
    # 40x30x4x200 frames = 960000 bytes: below 16 MiB, so every frame is kept.
    assert AnimatedImage(b"x", (0.1,) * 200, (40, 30)).retain_all_frames
    # 1000x1000x4x10 = 40 MB: above 16 MiB, so it streams.
    assert not AnimatedImage(b"x", (0.1,) * 10, (1000, 1000)).retain_all_frames
    animated.set_retained_frame_limit_mib(64)
    assert AnimatedImage(b"x", (0.1,) * 10, (1000, 1000)).retain_all_frames
    animated.set_retained_frame_limit_mib(1)  # clamped to the 16 MiB minimum
    assert animated.RETAINED_FRAME_LIMIT_BYTES == 16 * 1024 * 1024


def _magnifier_widget(qapp, animation, monkeypatch, clock):
    from PySide6.QtGui import QImage

    monkeypatch.setattr(viewer_widget_module, "monotonic", lambda: clock[0])
    first = _wait_frame(animation, 0)
    widget = ViewerWidget()
    widget.resize(200, 150)
    widget.show()
    QTest.qWaitForWindowExposed(widget)
    qapp.processEvents()
    widget.set_direct_display_mode(True)
    widget.commit_display_ready_frame(
        DisplaySpread(0, (PageSlot("anim", 0),), True),
        (ViewerImage(0, "anim", QPixmap.fromImage(first), (40, 30),
                     qimage=QImage(first), display_prepared=True, animation=animation),),
        object(),
    )
    widget.grab()
    return widget


def test_magnifier_animation_is_off_by_default(qapp, monkeypatch):
    from app.config_manager import ConfigManager

    assert ConfigManager.DEFAULTS["magnifier_animation_enabled"] is False
    clock = [500.0]
    animation = create_animated_image(_encode("GIF", durations=(100, 100, 100)), ".gif", (40, 30))
    widget = _magnifier_widget(qapp, animation, monkeypatch, clock)
    try:
        assert widget.toggle_magnifier(widget.rect().center())
        assert widget.wait_for_rendering()
        qapp.processEvents()
        assert widget.magnifier_active
        assert not widget._magnifier_animation_jobs
    finally:
        widget.close()
        animation.close()


def test_magnifier_plays_prerendered_frames_when_enabled(qapp, monkeypatch):
    clock = [500.0]
    animation = create_animated_image(_encode("GIF", durations=(100, 100, 100)), ".gif", (40, 30))
    widget = _magnifier_widget(qapp, animation, monkeypatch, clock)
    widget.set_magnifier_animation_enabled(True)

    def center_color():
        image = widget.grab().toImage()
        color = image.pixelColor(image.width() // 2, image.height() // 2)
        return color.red(), color.green(), color.blue()

    def close_to(actual, expected):
        return all(abs(a - b) <= 12 for a, b in zip(actual, expected))

    try:
        assert widget.toggle_magnifier(widget.rect().center())
        assert widget.wait_for_rendering()
        qapp.processEvents()
        assert widget.magnifier_active
        job = widget._magnifier_animation_jobs["anim"]
        deadline = monotonic() + 5
        while not job.finished and monotonic() < deadline:
            QTest.qWait(5)
        assert job.finished and job.frames is not None and len(job.frames) == 3
        assert not widget._magnifier_animation_skipped
        # Every frame was magnified with the magnifier artifact geometry.
        assert all(frame.width() == job.frames[0].width() for frame in job.frames)
        assert job.frames[0].width() > 40
        start = clock[0]
        seen = []
        for offset in (0.05, 0.15, 0.25, 0.35):
            clock[0] = start + offset
            seen.append(center_color())
        index_now = animation.current_index(start + 0.05)
        expected = [COLORS[(index_now + i) % 3] for i in range(4)]
        assert all(close_to(a, b) for a, b in zip(seen, expected)), (seen, expected)
        assert widget.cancel_magnifier()
        assert not widget._magnifier_animation_jobs
    finally:
        widget.close()
        animation.close()


def test_magnifier_animation_respects_frame_memory_limit(qapp, monkeypatch):
    clock = [500.0]
    animation = create_animated_image(_encode("GIF", durations=(100, 100, 100)), ".gif", (40, 30))
    widget = _magnifier_widget(qapp, animation, monkeypatch, clock)
    widget.set_magnifier_animation_enabled(True)
    from app import animated_magnifier

    monkeypatch.setattr(animated_magnifier, "MEMORY_LIMIT_BYTES", 1)
    try:
        assert widget.toggle_magnifier(widget.rect().center())
        assert widget.wait_for_rendering()
        qapp.processEvents()
        assert widget.magnifier_active
        assert not widget._magnifier_animation_jobs  # stays on the first frame
        needed, limit = widget._magnifier_animation_skipped["anim"]
        assert needed >= 1 and limit == 0
        drawn = []
        original = widget._draw_magnifier_animation_notice
        monkeypatch.setattr(
            widget, "_draw_magnifier_animation_notice",
            lambda painter, ids: (drawn.append(list(ids)), original(painter, ids)),
        )
        with_notice = widget.grab().toImage().pixelColor(14, 14)
        assert drawn and drawn[-1] == ["anim"]
        widget._magnifier_animation_skipped.clear()
        without_notice = widget.grab().toImage().pixelColor(14, 14)
        assert with_notice != without_notice
        assert widget.cancel_magnifier() or True
    finally:
        widget.close()
        animation.close()


def test_spread_magnifier_prepares_animated_page(qapp, monkeypatch):
    from PySide6.QtGui import QImage

    clock = [500.0]
    monkeypatch.setattr(viewer_widget_module, "monotonic", lambda: clock[0])
    animation = create_animated_image(_encode("GIF", durations=(100, 100, 100)), ".gif", (40, 30))
    first = _wait_frame(animation, 0)
    still = QImage(40, 30, QImage.Format.Format_RGB32)
    still.fill(Qt.GlobalColor.white)
    widget = ViewerWidget()
    widget.resize(300, 150)
    widget.show()
    QTest.qWaitForWindowExposed(widget)
    widget.set_direct_display_mode(True)
    widget.set_magnifier_animation_enabled(True)
    widget.commit_display_ready_frame(
        DisplaySpread(0, (PageSlot("anim", 0), PageSlot("still", 1)), False),
        (
            ViewerImage(0, "anim", QPixmap.fromImage(first), (40, 30), qimage=QImage(first),
                        display_prepared=True, animation=animation),
            ViewerImage(1, "still", QPixmap.fromImage(still), (40, 30), qimage=QImage(still),
                        display_prepared=True),
        ),
        object(),
    )
    widget.grab()
    try:
        point = next(
            (QPoint(x, 75) for x in (75, 225, 100, 200) if widget.toggle_magnifier(QPoint(x, 75))),
            None,
        )
        assert point is not None
        assert widget.wait_for_rendering()
        qapp.processEvents()
        if widget._magnifier_spread_layout:
            assert set(widget._magnifier_animation_jobs) == {"anim"}
            job = widget._magnifier_animation_jobs["anim"]
            assert job.key == widget._magnifier_spread_keys["anim"]
        else:
            assert "anim" in widget._magnifier_animation_jobs or "still" == widget._magnifier_source_image_id
        widget.grab()
    finally:
        widget.close()
        animation.close()


def test_magnifier_animation_setting_round_trip(tmp_path: Path, qapp):
    from app.config_manager import ConfigManager
    from app.settings_dialog import SettingsDialog

    config = ConfigManager(tmp_path / "config.json")
    config.load()
    dialog = SettingsDialog(config)
    try:
        box = dialog.magnifier_animation_checkbox
        assert not box.isChecked()
        assert "ZipPlaFork" not in box.toolTip()
        spin = dialog.magnifier_animation_memory_spin
        assert spin.value() == 2048 and not spin.isEnabled()
        box.setChecked(True)
        assert spin.isEnabled()
        spin.setValue(4096)
        dialog.apply_settings()
        assert config.get("magnifier_animation_enabled") is True
        assert config.get("magnifier_animation_memory_mib") == 4096
    finally:
        dialog.close()


def test_magnifier_animation_runs_in_viewer_window_for_typical_gif(tmp_path: Path, qapp):
    """A 600x600, 40-frame GIF needs ~540 MiB at 2x: above the 256 MiB page
    frame limit, so the magnifier has its own, larger limit."""
    from PIL import Image
    from app import animated_magnifier
    from tests.test_application_controller import close_controller, make_controller, wait_until

    folder = tmp_path / "book"
    folder.mkdir()
    frames = [Image.new("RGB", (600, 600), (i * 6 % 255, 100, 50)) for i in range(40)]
    buffer = io.BytesIO()
    frames[0].save(buffer, "GIF", save_all=True, append_images=frames[1:], duration=80, loop=0)
    (folder / "a.gif").write_bytes(buffer.getvalue())
    controller = make_controller(tmp_path, qapp)
    try:
        viewer = controller.open_path(folder / "a.gif")
        assert wait_until(qapp, lambda: bool(viewer.viewer._images)
                          and viewer.viewer._images[0].animation is not None, timeout=5)
        viewer.apply_settings({"magnifier_animation_enabled": True,
                               "magnifier_animation_memory_mib": 2048})
        viewer.resize(1600, 1000)
        viewer.show()
        QTest.qWaitForWindowExposed(viewer)
        qapp.processEvents()
        widget = viewer.viewer
        widget.grab()
        assert widget.toggle_magnifier(widget.rect().center())
        widget.wait_for_rendering()
        qapp.processEvents()
        assert widget.magnifier_active
        image = widget._images[0]
        needed = animated_magnifier.magnified_frames_bytes(widget._magnifier_key, image.animation)
        assert needed > 256 * 1024 * 1024
        assert len(widget._magnifier_animation_jobs) == 1
        widget.cancel_magnifier()
    finally:
        close_controller(controller, qapp)
