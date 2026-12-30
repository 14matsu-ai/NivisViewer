import gc
from pathlib import Path
import threading
import time
from types import SimpleNamespace
from zipfile import ZipFile

import pytest
from PIL import Image
from PySide6.QtCore import QTimer, QEvent, QCoreApplication, Qt, QPoint
from PySide6.QtWidgets import QMenu, QApplication, QWidget, QVBoxLayout, QSlider, QStatusBar

from app import browser_window as bw
from app.fullscreen_chrome import FullscreenChromeController
from app.settings_dialog import SettingsDialog
from app.system_file_opener import SystemFileOpener
from app.viewer_image_filters import (
    FOLDER_FILTER_DISABLED, ImageFilter, assign_folder_filter, folder_filter_for, save_filter_preset,
)
from tests.test_application_controller import make_controller, close_controller, wait_until
from tests.test_browser_file_operations import make_window, close_window, select_paths, finish_operation
from tests.test_external_archive_settings import make_config, FakeSevenZipLocator, FakeWinRARLocator
from tests.test_sprint15_controllers import chrome_window
from tests.test_viewer_shortcut_audit import book


@pytest.mark.parametrize('clear_all', [True, False])
def test_history(tmp_path, qapp, clear_all):
    folder = tmp_path / 'book'
    folder.mkdir()
    Image.new('RGB', (128, 192), 'blue').save(folder / '1.png')
    ctrl = make_controller(tmp_path / 'profile', qapp)
    try:
        ctrl.config.set('last_browser_path', str(tmp_path))
        browser = ctrl.show_browser_window()
        viewer = ctrl.open_path(folder)
        assert wait_until(qapp, lambda: bool(viewer.presentation_state.displayed), timeout=6)
        store = browser.metadata_store
        assert wait_until(qapp, lambda: bool(store.list_history()), timeout=6)
        if clear_all:
            assert browser.clear_history(confirm=False)
        else:
            store.remove_history(store.list_history()[0].path)
        assert not store.list_history()
        viewer.close()
        assert wait_until(qapp, lambda: not ctrl.viewer_windows, timeout=5)
        store.flush()
        assert not store.list_history()
        viewer = ctrl.open_path(folder)
        assert wait_until(qapp, lambda: bool(store.list_history()), timeout=6)
    finally:
        close_controller(ctrl, qapp)


def test_filter(tmp_path, qapp, monkeypatch):
    folder = tmp_path / 'books'
    old = folder / 'old'
    new = folder / 'new'
    old.mkdir(parents=True)
    w, co = make_window(tmp_path, qapp, folder)
    try:
        w.add_browser_bookmark(old, item_type='folder')
        preset = save_filter_preset(w.config, 'red', ImageFilter(temperature=25))
        assign_folder_filter(w.config, old, preset, recursive=True)
        assign_folder_filter(w.config, old / "off", FOLDER_FILTER_DISABLED, recursive=True)
        select_paths(w, [old])
        monkeypatch.setattr(w, '_prompt_for_filename', lambda *args: 'new')
        assert w.rename_selected_item()
        finish_operation(w, co, qapp)
        assert new.exists()
        assert folder_filter_for(w.config, new) == preset
        assert folder_filter_for(w.config, new / "off") is None
        assert folder_filter_for(w.config, old) is None
        assert w._browser_workflow.undo()
        finish_operation(w, co, qapp)
        assert old.is_dir()
        assert folder_filter_for(w.config, old) == preset
        assert folder_filter_for(w.config, old / "off") is None
        assert folder_filter_for(w.config, new) is None
        dest = tmp_path / "other"
        dest.mkdir()
        select_paths(w, [old])
        assert w.move_selected_to(dest)
        finish_operation(w, co, qapp)
        assert folder_filter_for(w.config, dest / "old") == preset
        assert folder_filter_for(w.config, dest / "old" / "off") is None
    finally:
        close_window(w, co, qapp)


def test_export_cleanup_after_failure(tmp_path, qapp, monkeypatch):
    page = tmp_path / 'src.png'
    Image.new('RGB', (100, 160), 'blue').save(page)
    book = tmp_path / 'test.zip'
    with ZipFile(book, 'w') as z:
        z.write(page, '1.png')
    ctrl = make_controller(tmp_path / 'profile', qapp)
    called = []
    monkeypatch.setattr(SystemFileOpener, 'open_with_default_application', lambda self, path, **kw: called.append(Path(path)) or SimpleNamespace(success=False, error_message='not opened'))
    try:
        viewer = ctrl.open_path(book)
        assert wait_until(qapp, lambda: bool(viewer.presentation_state.displayed), timeout=6)
        for i in range(3):
            viewer.open_current_with_application_picker()
            assert wait_until(qapp, lambda: len(called) > i, timeout=5)
    finally:
        close_controller(ctrl, qapp)
    assert not any((p.exists() for p in called))


@pytest.mark.parametrize('folder', [False, True])
def test_context_menu(tmp_path, qapp, monkeypatch, folder):
    root = tmp_path / 'book'
    root.mkdir()
    path = root / ('folder' if folder else 'test.png')
    if folder:
        path.mkdir()
    else:
        Image.new('RGB', (100, 100), 'red').save(path)
    w, co = make_window(tmp_path, qapp, root)
    try:
        select_paths(w, [path])
        orig = bw.has_nivis_cover if folder else Path.is_file
        checked = threading.Event()
        delay = []
        owner = threading.get_ident()

        def slow(self):
            if self == path and threading.get_ident() == owner and (not delay):
                time.sleep(0.2)
                delay.append(True)
            if self == path:
                checked.set()
            return orig(self)
        if folder:
            monkeypatch.setattr(bw, 'has_nivis_cover', slow)
        else:
            monkeypatch.setattr(Path, 'is_file', slow)

        def snapshot():
            QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
            qapp.processEvents()
            gc.collect()
            return (len(w.findChildren(QMenu, options=Qt.FindChildOption.FindDirectChildrenOnly)), len(w.findChildren(QWidget)))
        before = snapshot()
        for i in range(12):

            def stop():
                popup = QApplication.activePopupWidget()
                if popup:
                    popup.close()
            QTimer.singleShot(5, stop)
            w._show_context_menu(w.list_view.visualRect(w.list_view.currentIndex()).center(), keyboard=True)
        after = snapshot()
        assert checked.is_set()
        assert not delay
        assert before[0] == after[0]
    finally:
        close_window(w, co, qapp)


def test_viewer_menu(book, qapp):
    w, _ = book

    def count():
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        qapp.processEvents()
        gc.collect()
        return len(w.findChildren(QMenu, options=Qt.FindChildOption.FindDirectChildrenOnly))
    before = count()
    for i in range(12):
        QTimer.singleShot(5, lambda: QApplication.activePopupWidget().close() if QApplication.activePopupWidget() else None)
        w._show_viewer_context_menu(QPoint(50, 50))
    after = count()
    assert after == before


@pytest.mark.parametrize('reverse', [False, True])
def test_settings(tmp_path, qapp, reverse):
    config = make_config(tmp_path)
    win = str(tmp_path / 'WinRAR.exe')
    seven = str(tmp_path / '7z.exe')
    config.apply({'seven_zip_executable': seven} if reverse else {'winrar_executable': win}, save=True)
    dialog = SettingsDialog(config, seven_zip_locator=FakeSevenZipLocator(), winrar_locator=FakeWinRARLocator({win}), defer_tabs=True)
    dialog.tabs.setCurrentIndex(3)
    dialog.winrar_path_edit.setText(win if reverse else '')
    dialog.seven_zip_path_edit.setText('' if reverse else seven)
    done = []
    dialog.accepted.connect(lambda: done.append(True))
    dialog.accept()
    assert wait_until(qapp, lambda: bool(done))
    loaded = make_config(tmp_path)
    assert loaded.get('winrar_executable') == (win if reverse else '')
    assert loaded.get('seven_zip_executable') == ('' if reverse else seven)


def test_slider_lock(qapp, chrome_window):
    window = chrome_window
    central = QWidget(window)
    layout = QVBoxLayout(central)
    viewer = QWidget(central)
    slider = QSlider(Qt.Orientation.Horizontal, central)
    layout.addWidget(viewer)
    layout.addWidget(slider)
    window.setCentralWidget(central)
    status = QStatusBar(window)
    window.setStatusBar(status)
    ctrl = FullscreenChromeController(window, viewer=viewer, menu_bar=window.menuBar(), slider=slider, status_bar=status)
    window.resize(900, 650)
    window.show()
    try:
        ctrl.set_active(True)
        parent = ctrl.overlay_parent
        ctrl.process_pointer(parent.mapToGlobal(QPoint(100, parent.height() - 1)))
        slider.setSliderDown(True)
        assert ctrl.bottom_overlay.isVisible()
        ctrl.process_pointer(parent.mapToGlobal(QPoint(100, 1)))
        assert ctrl.bottom_overlay.isVisible()
    finally:
        slider.setSliderDown(False)
        ctrl.set_active(False)
        ctrl.shutdown()


def test_folder_rule_collision(tmp_path):
    from app.viewer_image_filters import relocate_folder_filters

    config = make_config(tmp_path)
    old, new = tmp_path / "old", tmp_path / "new"
    preset = save_filter_preset(config, "red", ImageFilter(temperature=25))
    assign_folder_filter(config, old, preset, recursive=True)
    assign_folder_filter(config, new, FOLDER_FILTER_DISABLED, recursive=True)
    relocate_folder_filters(config, [(old, new)])
    assert folder_filter_for(config, new) is None
    assert folder_filter_for(config, old) == preset


@pytest.mark.parametrize("mode", ["cancel", "stale", "handed_off", "swap"])
def test_export_ownership(tmp_path, mode):
    from app.viewer_external_open import PendingExport

    directory = tmp_path / "export"
    directory.mkdir()
    path = directory / "image.jpg"
    with path.open("xb") as stream:
        export = PendingExport(path, stream)
        stream.write(b"data")
    if mode == "handed_off":
        export.handed_off()
    if mode == "swap":
        path.rename(tmp_path / "old")
        path.write_bytes(b"another")
    if mode == "cancel":
        export.cleanup()
    del export
    gc.collect()
    if mode in ("cancel", "stale"):
        assert not directory.exists()
    else:
        assert path.read_bytes() == (b"another" if mode == "swap" else b"data")


def test_xcf_and_regular_generation_share_memory_limit(monkeypatch):
    from app.browser_generation_budget import BrowserGenerationBudget, MIB

    budget = BrowserGenerationBudget()
    monkeypatch.setattr(budget, "_allowance", lambda: (1, 300 * MIB))
    assert budget.try_reserve(256 * MIB, xcf=True)
    assert not budget.try_reserve(16 * MIB, xcf=True)
    assert not budget.try_reserve(64 * MIB)
    assert budget.try_reserve(16 * MIB)
    assert not budget.try_reserve(16 * MIB)
    budget.release(16 * MIB)
    budget.release(256 * MIB, xcf=True)
    assert budget.bytes == budget.active == budget.xcf_active == 0


@pytest.mark.parametrize("kind", ["seven_zip", "winrar"])
def test_edited_path_supersedes_probe(tmp_path, qapp, kind):
    config = make_config(tmp_path)
    old = str(tmp_path / "old.exe")
    new = str(tmp_path / "new.exe")
    dialog = SettingsDialog(config, seven_zip_locator=FakeSevenZipLocator(),
                            winrar_locator=FakeWinRARLocator({old, new}), defer_tabs=True)
    dialog.tabs.setCurrentIndex(3)
    edit = getattr(dialog, kind + "_path_edit")
    edit.setText(old)
    accepted = []
    dialog.accepted.connect(lambda: accepted.append(True))
    dialog.accept()
    edit.setText(new)
    assert dialog._probe_pool.waitForDone(3000)
    qapp.processEvents()
    assert not accepted
    assert edit.text() == new
    assert not config.get(kind + "_executable")
    dialog.accept()
    assert wait_until(qapp, lambda: bool(accepted))
    assert make_config(tmp_path).get(kind + "_executable") == new


def test_clear_before_deferred_open_projection(tmp_path, qapp, monkeypatch):
    from app.viewer_window import ViewerWindow

    folder = tmp_path / "book"
    folder.mkdir()
    Image.new("RGB", (128, 192), "blue").save(folder / "page.png")
    ctrl = make_controller(tmp_path / "profile", qapp)
    flush = ViewerWindow._flush_book_open_projection
    monkeypatch.setattr(ViewerWindow, "_flush_book_open_projection", lambda self: None)
    try:
        viewer = ctrl.open_path(folder)
        assert wait_until(qapp, lambda: bool(viewer.presentation_state.displayed), timeout=6)
        assert viewer._pending_book_open_projection is not None
        store = ctrl.metadata_store
        store.clear_history()
        flush(viewer)
        viewer._queue_metadata_progress()
        viewer.close()
        assert wait_until(qapp, lambda: not ctrl.viewer_windows, timeout=5)
        store.flush()
        assert not store.list_history()
    finally:
        close_controller(ctrl, qapp)
