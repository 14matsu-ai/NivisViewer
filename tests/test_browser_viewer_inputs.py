from contextlib import nullcontext
from pathlib import Path
from unittest.mock import Mock

import pytest
from PySide6.QtCore import QPoint, QTimer, Qt
from PySide6.QtGui import QContextMenuEvent, QKeySequence
from PySide6.QtWidgets import QMenu
from PySide6.QtTest import QTest

from app.config_manager import ConfigManager
from app.file_operation_panel import FileOperationPanel
from app.file_operation_service import FileOperationItemResult, FileOperationKind, FileOperationResult
from app.file_operation_identity import FileIdentity
from app.settings_dialog import SettingsDialog
from app.windows_recycle_bin import WindowsRecycleBin
from tests.test_application_controller import close_controller, make_controller, write_archive, write_image
from tests.test_browser_navigation_window import make_window
from tests.test_page_model import make_model, logical_indexes
from tests.test_viewer_side_folders import finish_navigation


def test_right_selection_from_thumbnail(tmp_path, qapp):
    folder = tmp_path / "images"
    for i in range(24):
        write_image(folder / f"{i:02}.png")
    window = make_window(tmp_path, folder, qapp)
    try:
        window.resize(1120, 600)
        dialog = SettingsDialog(window.config)
        assert dialog.browser_folder_gestures_checkbox.isChecked()
        dialog.browser_right_drag_selection.setChecked(True)
        assert not dialog.browser_folder_gestures_checkbox.isChecked()
        dialog.apply_settings()
        dialog.reject()
        assert ConfigManager(window.config.path).load()["browser_right_drag_selection"]
        view = window.list_view
        assert not view.browser_folder_gestures_enabled
        qapp.processEvents()
        def point(row):
            return view.visualRect(view.model().index(row, 0)).center()

        def drag(a, b, modifiers=Qt.NoModifier):
            QTest.mousePress(view.viewport(), Qt.RightButton, modifiers, point(a))
            QTest.mouseMove(view.viewport(), point(b))
            QTest.mouseRelease(view.viewport(), Qt.RightButton, modifiers, point(b))
            assert view.consume_folder_gesture_context_menu_suppression()
            assert view.currentIndex().row() == b
            return {index.row() for index in view.selectedIndexes()}

        assert drag(1, 0) == {0, 1}
        assert drag(2, 1, Qt.ControlModifier) == {0, 1, 2}
        assert drag(1, 2) == {1, 2}
        QTest.mouseClick(view.viewport(), Qt.RightButton, Qt.NoModifier, point(0))
        assert not view.consume_folder_gesture_context_menu_suppression()
        view.verticalScrollBar().setValue(view.verticalScrollBar().maximum())
        qapp.processEvents()
        last = view.model().rowCount() - 1
        blank = next(pos for x in range(view.viewport().width())
                     if not view.indexAt(pos := QPoint(x, point(last).y())).isValid())
        QTest.mousePress(view.viewport(), Qt.RightButton, pos=blank)
        QTest.mouseMove(view.viewport(), point(last))
        assert last in {index.row() for index in view.selectedIndexes()}
        assert view.cancel_interaction()
        QTest.mouseRelease(view.viewport(), Qt.RightButton, pos=point(last))
        assert view.consume_folder_gesture_context_menu_suppression()
        dialog = SettingsDialog(window.config)
        assert not dialog.browser_folder_gestures_checkbox.isChecked()
        dialog._reset_mouse_scope()
        dialog.apply_settings()
        dialog.reject()
        assert view.browser_folder_gestures_enabled and not view._right_select
    finally:
        window.close()


def test_right_band_keyboard_targets_and_escape(tmp_path, qapp, monkeypatch):
    folder = tmp_path / "images"
    for row in range(120):
        write_image(folder / f"{row:03}.png")
    window = make_window(tmp_path, folder, qapp)
    try:
        window.resize(1500, 900)
        window.config.apply(dict(browser_right_drag_selection=True, thumbnail_size=80))
        view = window.list_view
        viewport = view.viewport()
        window.activateWindow()
        view.setFocus()
        qapp.processEvents()

        def point(row):
            return view.visualRect(view.model().index(row, 0)).center()

        def selected():
            return {index.row() for index in view.selectedIndexes()}

        opened = []
        menus = []
        captured = []
        monkeypatch.setattr(window, "open_item", lambda index: opened.append(index.row()))
        def dismiss_menu():
            for popup in qapp.topLevelWidgets():
                if isinstance(popup, QMenu) and popup.isVisible():
                    menus.append(selected())
                    popup.close()

        monkeypatch.setattr(window, "_capture_recycle_selection",
                            lambda paths, **kwargs: captured.append([Path(p).name for p in paths]))
        QTest.mouseClick(viewport, Qt.LeftButton, pos=point(0))
        QTest.mousePress(viewport, Qt.RightButton, pos=point(2))
        QTest.mouseMove(viewport, point(3))
        QTest.mouseRelease(viewport, Qt.RightButton, pos=point(3))
        QTest.keyClick(view, Qt.Key_Return)
        assert opened == [3]
        QTimer.singleShot(20, dismiss_menu)
        qapp.sendEvent(view, QContextMenuEvent(QContextMenuEvent.Keyboard, point(0),
                                               viewport.mapToGlobal(point(0))))
        assert menus == [{2, 3}]
        assert selected() == {2, 3}
        changes = []
        view.selectionModel().selectionChanged.connect(lambda *_: changes.append(1))
        QTest.mousePress(viewport, Qt.RightButton, pos=point(0))
        end = QPoint(viewport.width() - 10, viewport.height() - 15)
        QTest.mouseMove(viewport, end)
        assert selected() == set(range(120))
        assert len(changes) == 1
        epoch = window._list_selection_epoch
        QTest.mouseMove(viewport, end - QPoint(1, 0))
        assert len(changes) == 1 and window._list_selection_epoch == epoch
        QTest.keyClick(view, Qt.Key_Escape)
        QTest.mouseRelease(viewport, Qt.RightButton, pos=point(5))
        assert view.consume_folder_gesture_context_menu_suppression()
        assert selected() == {2, 3} and view.currentIndex().row() == 3
        window.move_selected_to_recycle_bin()
        assert captured == [["002.png", "003.png"]]
        QTest.mouseClick(viewport, Qt.LeftButton, Qt.ShiftModifier, point(5))
        assert selected() == {3, 4, 5}

        # Drag entirely in empty space, then try keyboard activation again.
        window.resize(1500, 1900)
        qapp.processEvents()
        blank = QPoint(10, viewport.height() - 10)
        assert not view.indexAt(blank).isValid()
        QTest.mousePress(viewport, Qt.RightButton, pos=blank)
        QTest.mouseRelease(viewport, Qt.RightButton, pos=blank + QPoint(100, 0))
        assert not selected() and not view.currentIndex().isValid()
        QTest.keyClick(view, Qt.Key_Return)
        assert opened == [3]
        assert not window.selected_file_operation_paths()

        other = tmp_path / "other"
        write_image(other / "only.png")
        QTest.mouseClick(viewport, Qt.LeftButton, pos=point(2))
        QTest.mousePress(viewport, Qt.RightButton, pos=point(3))
        QTest.mouseMove(viewport, point(5))
        window.set_current_folder(other)
        assert window.wait_for_scan()
        before_release = window.selected_file_operation_paths()
        QTest.mouseRelease(viewport, Qt.RightButton, pos=point(0))
        assert window.selected_file_operation_paths() == before_release
        assert all(Path(p).parent == other for p in before_release)
    finally:
        window.close()


@pytest.mark.parametrize("reason,detail", [
    ("recycle_network", "ネットワーク"),
    ("source_changed", "選び直"),
    ("recycle_not_confirmed", "元の場所"),
    ("RecycleItem: HRESULT 0x80070020", "使用中"),
    ("RecycleItem: HRESULT 0x80070005", "アクセス"),
    ("RecycleItem: HRESULT 0x80004005", "0x80004005"),
])
def test_recycle_error_guidance(tmp_path, reason, detail):
    path = tmp_path / "target"
    path.touch()
    shell = Mock()
    shell.recycle.side_effect = OSError(reason)
    result = WindowsRecycleBin(shell_operation=Mock())._recycle_confirmed(
        str(path), FileIdentity.from_stat(path.lstat()), cancelled=None,
        shell_context=lambda: nullcontext(shell))
    assert not result.success and detail in result.error_message
    shell.recycle.assert_called_once()
    assert path.exists()


@pytest.mark.parametrize("cover", [True, False])
@pytest.mark.parametrize("direction", ["ltr", "rtl"])
def test_shifted_pair_after_mode_change(cover, direction):
    model = make_model([(100, 200)] * 9, single_first_page=cover, reading_direction=direction)
    if cover:
        model.next()
    model.next_single()
    pair = logical_indexes(model)
    for _ in range(2):
        model.update_options(view_mode="single")
        assert logical_indexes(model) == pair[:1]
        model.update_options(view_mode="spread")
        assert logical_indexes(model) == pair
        model.next()
        model.previous()
        assert logical_indexes(model) == pair
    model.update_options(view_mode="single")
    model.next()
    model.update_options(view_mode="spread")
    assert not model.sliding_spread
    assert model.focused_index == pair[1]


def key(viewer, sequence):
    combination = QKeySequence(sequence)[0]
    QTest.keyClick(viewer.viewer, combination.key(), combination.keyboardModifiers())
    QTest.qWait(35)


@pytest.mark.parametrize("hide", [True, False])
def test_fullscreen_and_explicit_book_from_child_listing(tmp_path, qapp, hide):
    root = tmp_path / "books"
    write_archive(root / "01.zip")
    write_archive(root / "05.zip")
    write_image(root / "03.png")
    (root / "04").mkdir()
    folder = root / "02"
    for i in range(3):
        write_image(folder / f"{i}.png")
    controller = make_controller(tmp_path, qapp)
    try:
        controller.config.apply(dict(browser_folders_first=False, hide_ui_in_fullscreen=hide,
                                     mouse_side_buttons_folder_navigation=False))
        browser = controller.create_browser_window()
        browser.set_current_folder(folder)
        assert browser.wait_for_scan()
        viewer = controller.open_path(folder / "1.png", browser_snapshot=browser.adjacent_book_snapshot(folder))
        finish_navigation(controller, qapp, viewer)
        viewer.activateWindow()
        viewer.viewer.setFocus()
        QTest.qWait(35)
        for binding in ("F11", "K", "Ctrl+K", "F"):
            controller.config.apply({"shortcut_bindings": {"viewer": {"viewer_toggle_fullscreen": [binding]}}})
            key(viewer, binding)
            assert viewer._is_fullscreen_mode()
            key(viewer, binding)
            assert not viewer._is_fullscreen_mode()
        key(viewer, "F")
        viewer._show_recycle_failure("HRESULT 0x80070020")
        assert viewer.viewer._filter_notice_text == viewer.status.currentMessage() == "HRESULT 0x80070020"
        for sequence, expected in [("Ctrl+PgDown", "05.zip"), ("Ctrl+PgUp", "02"), ("Ctrl+PgUp", "01.zip")]:
            key(viewer, sequence)
            finish_navigation(controller, qapp, viewer)
            assert Path(viewer.book_session.source.source_path) == root / expected
        viewer.viewer_previous_book_action.trigger()
        finish_navigation(controller, qapp, viewer)
        assert Path(viewer.book_session.source.source_path) == root / "01.zip"
        controller.config.apply({"loop_book_navigation": True, "shortcut_bindings": {
            "viewer": {"viewer_previous_book": ["Ctrl+J"]}}})
        key(viewer, "Ctrl+J")
        finish_navigation(controller, qapp, viewer)
        assert Path(viewer.book_session.source.source_path) == root / "05.zip"
        viewer.viewer_next_book_action.trigger()
        finish_navigation(controller, qapp, viewer)
        assert Path(viewer.book_session.source.source_path) == root / "01.zip"
        # End the synthetic Ctrl shortcut sequence with a plain key so Qt
        # does not treat the next test's current-index change as a Ctrl click.
        key(viewer, "Esc")
        assert not viewer._is_fullscreen_mode()
        assert qapp.keyboardModifiers() == Qt.NoModifier
    finally:
        close_controller(controller, qapp)


def test_partial_recycle_panel(qapp):
    panel = FileOperationPanel()
    try:
        result = FileOperationResult(FileOperationKind.RECYCLE, (
            FileOperationItemResult("ok", None, True, source_removed=True),
            FileOperationItemResult("failed", None, False, error_message="HRESULT 0x80070020"),
        ))
        panel.show_result(result)
        message = panel.summary_label.text()
        assert "成功1件" in message and "失敗1件" in message
        assert "0x80070020" in message
    finally:
        panel.close()


@pytest.mark.parametrize("right_mode", ["gesture", "selection", "off"])
def test_shift_band_from_items(tmp_path, qapp, monkeypatch, right_mode):
    folder = tmp_path / "images"
    for row in range(60):
        write_image(folder / f"{row:03}.png")
    window = make_window(tmp_path, folder, qapp)
    try:
        window.resize(1200, 540)
        window.config.apply(dict(browser_right_drag_selection=right_mode == "selection",
                                 browser_folder_gestures_enabled=right_mode == "gesture",
                                 thumbnail_size=100))
        view = window.list_view
        viewport = view.viewport()
        window.activateWindow()
        view.setFocus()
        qapp.processEvents()

        def point(row):
            return view.visualRect(view.model().index(row, 0)).center()

        def selected():
            return {i.row() for i in view.selectedIndexes()}

        def press(row):
            QTest.mousePress(viewport, Qt.LeftButton, Qt.ShiftModifier, point(row))

        def release(pos):
            QTest.mouseRelease(viewport, Qt.LeftButton, Qt.NoModifier, pos)

        opened, clicks, menus, captured = [], [], [], []
        drag, rate = Mock(), Mock()
        monkeypatch.setattr(view, "_execute_path_drag", drag)
        monkeypatch.setattr(window, "set_rating_for_paths", rate)
        monkeypatch.setattr(window, "open_item", lambda index: opened.append(index.row()))
        monkeypatch.setattr(window, "_capture_recycle_selection",
                            lambda paths, **kw: captured.append([Path(p).name for p in paths]))
        QTest.mouseClick(viewport, Qt.LeftButton, pos=point(0))
        view.clicked.connect(lambda index: clicks.append(index.row()))
        with monkeypatch.context() as patch:
            patch.setattr(window, "_rating_hit", lambda pos: (view.model().item_at(4), 3))
            press(4)
            QTest.mouseMove(viewport, point(2))
            release(point(2))
        assert selected() == {0, 2, 3, 4}
        assert view.currentIndex().row() == 2
        rate.assert_not_called()
        changes = []
        view.selectionModel().selectionChanged.connect(lambda *_: changes.append(1))
        press(4)
        QTest.mouseMove(viewport, point(6))
        QTest.mouseMove(viewport, point(6) + QPoint(1, 0))
        assert selected() == {0, 2, 3, 4, 5, 6} and len(changes) == 1
        QTest.keyClick(view, Qt.Key_Escape)
        release(point(6))
        assert selected() == {0, 2, 3, 4} and view.currentIndex().row() == 2
        assert not clicks and not opened
        drag.assert_not_called()

        def dismiss():
            for popup in qapp.topLevelWidgets():
                if isinstance(popup, QMenu) and popup.isVisible():
                    menus.append(selected())
                    popup.close()

        QTest.keyClick(view, Qt.Key_Return)
        assert opened == [2]
        QTimer.singleShot(20, dismiss)
        qapp.sendEvent(view, QContextMenuEvent(QContextMenuEvent.Keyboard, point(0),
                                               viewport.mapToGlobal(point(0))))
        assert menus == [{0, 2, 3, 4}]
        window.move_selected_to_recycle_bin()
        assert captured == [["000.png", "002.png", "003.png", "004.png"]]
        press(5)
        release(point(5) + QPoint(qapp.startDragDistance() - 1, 0))
        assert clicks == [5] and selected() == {2, 3, 4, 5}

        press(1)
        scroll = view.verticalScrollBar()
        scroll.setValue(view.gridSize().height())
        qapp.processEvents()
        assert scroll.value() > 0
        end = QPoint(point(1).x(), viewport.height() - 10)
        QTest.mouseMove(viewport, end)
        release(end)
        assert 1 in selected() and max(selected()) > 5
        assert view.currentIndex().row() in selected()

        other = tmp_path / "next"
        write_image(other / "new.png")
        scroll.setValue(0)
        press(2)
        QTest.mouseMove(viewport, point(4))
        window.set_current_folder(other)
        assert window.wait_for_scan()
        before = window.selected_file_operation_paths()
        release(point(0))
        assert before == window.selected_file_operation_paths()
        assert all(Path(path).parent == other for path in before)
        qapp.processEvents()
        gap = QPoint(viewport.width() - 5, point(0).y())
        assert not view.indexAt(gap).isValid()
        press(0)
        QTest.mouseMove(viewport, gap)
        release(gap)
        assert selected() == {0} and view.currentIndex().row() == 0
        assert clicks == [5] and opened == [2]
        drag.assert_not_called()
    finally:
        window.close()
