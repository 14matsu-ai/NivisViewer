from collections import Counter
from threading import current_thread
from time import monotonic

import pytest
from PySide6.QtCore import QEvent, QItemSelectionModel, QPoint, QPointF, QRect, QSize, Qt
from PySide6.QtGui import QDragEnterEvent, QDropEvent, QImage, QMouseEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QListView, QStyledItemDelegate

from app.browser_model import BrowserItem, BrowserItemKind, BrowserItemModel
from app.browser_thumbnail_grid import THUMBNAIL_ARRANGEMENT_LABELS
from app.browser_window import BrowserWindow
from app.config_manager import ConfigManager
from app.drag_drop import build_path_mime_data
from app.explorer_list_view import ExplorerListView
from app.settings_dialog import SettingsDialog
from app.thumbnail_provider import BrowserThumbnailProvider


MINIMUM = QSize(112, 90)
CELL = QSize(100, 80)
SETTING = "browser_thumbnail_arrangement"


class FixedCellDelegate(QStyledItemDelegate):
    def __init__(self, parent):
        super().__init__(parent)
        self.measurements = 0

    def sizeHint(self, _option, _index):
        self.measurements += 1
        return CELL


def make_grid(tmp_path, qapp, count=101):
    view = ExplorerListView()
    model = BrowserItemModel(view)
    model.set_items([
        BrowserItem(f"{row:05d}", tmp_path / f"{row:05d}", BrowserItemKind.FOLDER, None)
        for row in range(count)
    ])
    view.setModel(model)
    view.setItemDelegate(FixedCellDelegate(view))
    view.setViewMode(QListView.ViewMode.IconMode)
    view.setMovement(QListView.Movement.Static)
    view.ensure_viewport_drop_target()
    view.setSelectionMode(QListView.SelectionMode.ExtendedSelection)
    view.setVerticalScrollMode(QListView.ScrollMode.ScrollPerPixel)
    view.setUniformItemSizes(True)
    view.set_thumbnail_grid(MINIMUM, CELL.height(), "left")
    view.resize(423, 210)
    view.show()
    view.doItemsLayout()
    qapp.processEvents()
    return view


def settle_grid(view):
    deadline = monotonic() + 2
    while view._thumbnail_layout_timer.isActive() and monotonic() < deadline:
        QTest.qWait(5)
    assert not view._thumbnail_layout_timer.isActive()


def cell(view, row):
    return view.visualRect(view.model().index(row, 0))


def assert_visible_rows_match_native(view):
    count = view.model().rowCount()
    viewport = view.viewport().rect()
    actual = [row for row in range(count) if cell(view, row).intersects(viewport)]
    region = view.thumbnail_visible_rows(count)
    assert actual == ([] if region is None else list(range(region[0], region[1] + 1)))


@pytest.mark.parametrize("mode", list(THUMBNAIL_ARRANGEMENT_LABELS))
def test_arrangement_preserves_cells_and_column_positions_in_short_final_row(tmp_path, qapp, mode):
    view = make_grid(tmp_path, qapp, count=11)
    try:
        view.set_thumbnail_grid(MINIMUM, CELL.height(), mode)
        settle_grid(view)
        width = view.viewport().width()
        columns = view.thumbnail_columns()
        assert columns == 3
        x_pitch = cell(view, 1).left() - cell(view, 0).left()
        y_pitch = cell(view, columns).top() - cell(view, 0).top()
        assert x_pitch == (MINIMUM.width() if mode in {"left", "center"} else (width - 1) // columns)
        assert y_pitch == MINIMUM.height() + (x_pitch - MINIMUM.width() if mode == "uniform" else 0)
        assert cell(view, 0).size() == CELL
        left = cell(view, 0).left()
        right = width - 1 - cell(view, columns - 1).right()
        if mode == "left":
            assert left == (MINIMUM.width() - CELL.width()) // 2
            assert right > left
        else:
            assert abs(left - right) <= 2
        assert cell(view, 9).left() == cell(view, 0).left()
        assert cell(view, 10).left() == cell(view, 1).left()
        assert_visible_rows_match_native(view)
        view.verticalScrollBar().setValue(view.verticalScrollBar().maximum())
        assert_visible_rows_match_native(view)
    finally:
        view.close()


@pytest.mark.parametrize("mode", list(THUMBNAIL_ARRANGEMENT_LABELS))
@pytest.mark.parametrize("width,columns", [(95, 1), (224, 1), (225, 2), (336, 2), (337, 3)])
def test_columns_match_native_at_strict_width_boundaries(tmp_path, qapp, mode, width, columns):
    view = make_grid(tmp_path, qapp)
    try:
        view.set_thumbnail_grid(MINIMUM, CELL.height(), mode)
        view.resize(view.width() + width - view._native_thumbnail_width(), view.height())
        settle_grid(view)
        assert view._native_thumbnail_width() == width
        assert view.thumbnail_columns() == columns
        assert cell(view, columns - 1).top() == cell(view, 0).top()
        assert cell(view, columns).top() > cell(view, 0).top()
        assert cell(view, columns).size() == CELL
        assert_visible_rows_match_native(view)
    finally:
        view.close()


def test_scroll_anchor_and_selection_survive_mode_and_column_changes(tmp_path, qapp):
    view = make_grid(tmp_path, qapp)
    try:
        selected = view.model().index(25, 0)
        view.selectionModel().setCurrentIndex(selected, QItemSelectionModel.SelectionFlag.Select)
        view.verticalScrollBar().setValue(738)
        anchor = view.thumbnail_visible_rows(view.model().rowCount())[0]
        original_y = cell(view, anchor).top()
        view.set_thumbnail_grid(MINIMUM, CELL.height(), "uniform")
        assert cell(view, anchor).top() == original_y
        for width in (380, 351, 324, 298):
            view.resize(width, view.height())
        settle_grid(view)
        assert view.thumbnail_columns() == 2
        assert cell(view, anchor).top() == original_y
        assert view.currentIndex() == selected and view.selectedIndexes() == [selected]
        assert_visible_rows_match_native(view)
    finally:
        view.close()


def test_resize_burst_skips_relayout_for_same_columns_and_coalesces_new_pitch(tmp_path, qapp):
    view = make_grid(tmp_path, qapp, count=1000)
    delegate = view.itemDelegate()
    try:
        delegate.measurements = 0
        for width in (424, 425, 426, 427, 428):
            view.resize(width, view.height())
        settle_grid(view)
        assert delegate.measurements == 0
        view.set_thumbnail_grid(MINIMUM, CELL.height(), "justify")
        delegate.measurements = 0
        for width in (430, 438, 442, 457, 465):
            view.resize(width, view.height())
        settle_grid(view)
        assert view.thumbnail_columns() == 4
        assert 0 < delegate.measurements <= 2  # uniform size hint once per Qt layout
    finally:
        view.close()


@pytest.mark.parametrize("mode", ["center", "uniform"])
def test_native_hits_keyboard_band_and_folder_drop_share_layout(tmp_path, qapp, mode):
    view = make_grid(tmp_path, qapp)
    try:
        view.set_thumbnail_grid(MINIMUM, CELL.height(), mode)
        columns = view.thumbnail_columns()
        QTest.mouseClick(view.viewport(), Qt.MouseButton.LeftButton, pos=cell(view, 1).center())
        assert view.currentIndex().row() == 1
        QTest.keyClick(view, Qt.Key.Key_Down)
        assert view.currentIndex().row() == 1 + columns
        view.clearSelection()
        start = QPoint(1, cell(view, columns).top() - 1)
        finish = cell(view, columns + 1).center()
        shift = Qt.KeyboardModifier.ShiftModifier
        QTest.mousePress(view.viewport(), Qt.MouseButton.LeftButton, shift, start)
        move = QMouseEvent(QEvent.Type.MouseMove, QPointF(finish),
                           QPointF(view.viewport().mapToGlobal(finish)), Qt.MouseButton.NoButton,
                           Qt.MouseButton.LeftButton, shift)
        qapp.sendEvent(view.viewport(), move)
        QTest.mouseRelease(view.viewport(), Qt.MouseButton.LeftButton, shift, finish)
        rectangle = QRect(start, finish).normalized()
        assert sorted(index.row() for index in view.selectedIndexes()) == [
            row for row in range(view.model().rowCount()) if cell(view, row).intersects(rectangle)
        ]

        dropped = []
        view.resolved_paths_dropped.connect(
            lambda _paths, index, *_rest: dropped.append(view.model().item_at(index))
        )
        mime = build_path_mime_data((str(tmp_path / "outgoing.txt"),))
        point = cell(view, columns + 1).center()
        enter = QDragEnterEvent(point, Qt.DropAction.CopyAction, mime,
                                Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
        qapp.sendEvent(view.viewport(), enter)
        drop = QDropEvent(QPointF(point), Qt.DropAction.CopyAction, mime,
                          Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
        qapp.sendEvent(view.viewport(), drop)
        assert drop.isAccepted()
        assert dropped == [view.model().item_at(columns + 1)]
        assert dropped[0].kind is BrowserItemKind.FOLDER
    finally:
        view.close()


def wait_until(qapp, predicate):
    deadline = monotonic() + 5
    while not predicate() and monotonic() < deadline:
        qapp.processEvents()
        QTest.qWait(5)
    assert predicate()


def test_settings_apply_live_with_stable_thumbnail_cache_and_new_visible_requests(tmp_path, qapp, monkeypatch):
    folder = tmp_path / "contents"
    folder.mkdir()
    for row in range(60):
        (folder / f"{row:03d}.png").touch()
    config = ConfigManager(tmp_path / "config.json")
    config.load()
    config.apply({"last_browser_path": str(folder), "browser_item_spacing_x": 10,
                  "browser_item_spacing_y": 8}, save=True)
    assert config.get(SETTING) == "justify"
    loads = Counter()
    main = current_thread()

    def load(item, size):
        assert current_thread() is not main
        loads[item.path.name] += 1
        image = QImage(24, 32, QImage.Format.Format_RGB32)
        image.fill(Qt.GlobalColor.blue)
        return image

    provider = BrowserThumbnailProvider(loader=load, disk_cache_enabled=False)
    window = BrowserWindow(config_manager=config, thumbnail_provider=provider)
    window.resize(850, 520)
    window.show()
    settings = SettingsDialog(config, window)
    try:
        assert window.wait_for_scan()
        spec = window.thumbnail_render_spec
        generation = window._generation
        delegate_size = window.item_delegate.cell_size
        wait_until(qapp, lambda: bool(loads) and provider.pending_count == 0)
        warm = set(loads)
        assert len(warm) < 60
        monkeypatch.setattr(window, "refresh_current_folder", lambda: pytest.fail("unexpected folder refresh"))
        clear_cache = provider.clear_memory_cache

        def check_cache_clear(*, closing=False):
            if not closing:
                pytest.fail("unexpected cache clear")
            clear_cache(closing=True)

        monkeypatch.setattr(provider, "clear_memory_cache", check_cache_clear)
        combo = settings.browser_thumbnail_arrangement_combo
        assert combo.currentData() == "justify"
        assert [combo.itemData(i) for i in range(combo.count())] == list(THUMBNAIL_ARRANGEMENT_LABELS)
        for mode in ("center", "justify", "uniform", "left", "center"):
            combo.setCurrentIndex(combo.findData(mode))
            settings.apply_settings()
            window.resize(window.width() + 13, window.height())
            settle_grid(window.list_view)
            assert window.browser_thumbnail_arrangement == mode
            assert window.thumbnail_render_spec == spec and window._generation == generation
            assert window.item_delegate.cell_size == delegate_size
        reloaded = ConfigManager(config.path)
        reloaded.load()
        assert reloaded.get(SETTING) == "center"
        scrollbar = window.list_view.verticalScrollBar()
        scrollbar.setValue(scrollbar.maximum())
        wait_until(qapp, lambda: bool(set(loads) - warm) and provider.pending_count == 0)
        assert all(loads[name] == 1 for name in warm)
    finally:
        settings.close()
        window.close()
        qapp.processEvents()
        provider.close()
