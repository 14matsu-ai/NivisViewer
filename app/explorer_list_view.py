from __future__ import annotations

import logging

from PySide6.QtCore import (
    QEvent,
    QItemSelection,
    QItemSelectionModel,
    QModelIndex,
    QPoint,
    QRect,
    QSize,
    QTimer,
    Qt,
    Signal,
)
from PySide6.QtGui import (
    QColor,
    QDrag,
    QDragEnterEvent,
    QDragLeaveEvent,
    QDropEvent,
    QFocusEvent,
    QKeyEvent,
    QMouseEvent,
    QPaintEvent,
    QPainter,
    QPen,
    QWheelEvent,
)
from PySide6.QtWidgets import (
    QApplication, QListView, QRubberBand, QScrollBar, QStyle, QStyleOption, QTreeView,
)

from .item_tooltip_controller import ItemTooltipController

from .browser_pointer_controller import (
    BrowserPointerController,
    BrowserPointerState,
)
from .browser_wheel_scroll import BrowserWheelScrollAccumulator
from .browser_thumbnail_grid import arrange_thumbnail_grid
from .drag_drop import (
    DragPaths,
    FileDragController,
    is_internal_path_mime,
    paths_from_mime_data,
)
from .folder_tree_pointer import FolderTreePointerController, FolderTreePointerState
from .mouse_gesture import MouseGestureRecognizer
from .gesture_trail import draw_gesture_trail


class _PreparingScrollBar(QScrollBar):
    preparing = Signal(int, int)

    def __init__(self, parent):
        super().__init__(Qt.Orientation.Vertical, parent)
        # Qt emits this after calculating sliderPosition, before committing
        # value/viewport changes. Native wheel/drag/key behavior stays in Qt.
        self.actionTriggered.connect(self._prepare_action)

    def _prepare_action(self, _action):
        self._prepare(self.sliderPosition())

    def _prepare(self, value):
        target = max(self.minimum(), min(self.maximum(), int(value)))
        if target != self.value():
            self.preparing.emit(self.value(), target)

    def setValue(self, value):
        self._prepare(value)
        super().setValue(value)


class ExplorerListView(QListView):
    """Path-based Explorer input with no standard drag/rubber-band overlap."""

    paths_dropped = Signal(object, object, object, object)
    resolved_paths_dropped = Signal(object, object, object, object, object)
    enterActivated = Signal(QModelIndex)
    itemPressCaptured = Signal(str)
    itemReleaseConfirmed = Signal(str)
    paintCompleted = Signal()
    paintStarting = Signal()
    scrollPreparing = Signal(int, int)
    folderGestureRecognized = Signal(str)
    thumbnailLayoutChanged = Signal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._thumbnail_minimum = None
        self._thumbnail_item_height = 0
        self._thumbnail_arrangement = "left"
        self._thumbnail_grid = None
        self._thumbnail_left = 0
        self._thumbnail_viewport_size = QSize()
        self.reflowing_thumbnail_grid = False
        self._thumbnail_layout_timer = QTimer(self)
        self._thumbnail_layout_timer.setSingleShot(True)
        self._thumbnail_layout_timer.setInterval(16)
        self._thumbnail_layout_timer.timeout.connect(self._apply_thumbnail_grid)
        self._scroll_trace = None
        self._prepared_move = None
        self._announcing_scroll = False
        scrollbar = _PreparingScrollBar(self)
        self.setVerticalScrollBar(scrollbar)
        self._committed_scroll_value = scrollbar.value()
        scrollbar.valueChanged.connect(self._remember_scroll_value)
        scrollbar.preparing.connect(self._announce_scroll)
        self.pointer_controller = BrowserPointerController()
        # Compatibility name used by BrowserWindow and older integrations.
        self.selection_controller = self.pointer_controller
        self._selection_anchor_path: str | None = None
        self._rubber_band = QRubberBand(QRubberBand.Shape.Rectangle, self.viewport())
        self._drag_started = False
        self._drop_in_progress = False
        self._drop_hover_enabled = False
        self._drop_hover_path: str | None = None
        self.drop_action_resolver = None
        self._notify_after_next_paint = False
        self.browser_folder_gestures_enabled = True
        self.shift_select_from_item = True
        self._right_select = self._right_pressed = False
        self.mouse_gesture_show_trail = True
        self.mouse_gesture_min_distance = 36
        self._folder_gesture_recognizer = MouseGestureRecognizer(
            max(
                self.mouse_gesture_min_distance,
                QApplication.startDragDistance(),
            ),
            axis_dominance_ratio=1.2,
        )
        self._folder_gesture_trail: list[QPoint] = []
        self._folder_gesture_right_button_down = False
        self._suppress_folder_gesture_context_menu = False
        self._wheel_scroll = BrowserWheelScrollAccumulator()
        self.drag_paths = DragPaths()
        self._item_tooltips = ItemTooltipController(self)
        self.setAcceptDrops(True)
        self.viewport().setAcceptDrops(True)
        # All source drags are created by start_path_drag(). Qt's standard
        # startDrag and rubber-band paths stay disabled.
        self.setDragEnabled(False)
        self.setDragDropMode(QListView.DragDropMode.DropOnly)

    def set_thumbnail_grid(self, minimum: QSize, item_height: int, arrangement: str) -> None:
        self._thumbnail_minimum = QSize(minimum)
        self._thumbnail_item_height = item_height
        self._thumbnail_arrangement = arrangement
        self.setResizeMode(QListView.ResizeMode.Fixed)
        self._apply_thumbnail_grid()

    def _native_thumbnail_width(self) -> int:
        # IconMode reserves an AsNeeded vertical scrollbar in its wrapping
        # bounds even while the scrollbar is hidden.
        width = self.maximumViewportSize().width()
        style = self.style()
        scrollbar = self.verticalScrollBar()
        if (
            self.verticalScrollBarPolicy() == Qt.ScrollBarPolicy.ScrollBarAsNeeded
            and not style.pixelMetric(QStyle.PixelMetric.PM_ScrollView_ScrollBarOverlap, None, scrollbar)
        ):
            width -= style.pixelMetric(QStyle.PixelMetric.PM_ScrollBarExtent, None, scrollbar)
            if style.styleHint(QStyle.StyleHint.SH_ScrollView_FrameOnlyAroundContents, None, self):
                option = QStyleOption()
                option.initFrom(self)
                width -= 2 * style.pixelMetric(QStyle.PixelMetric.PM_DefaultFrameWidth, option, self)
        return max(1, width)

    def thumbnail_columns(self) -> int:
        if self._thumbnail_grid is not None:
            return self._thumbnail_grid.columns
        return max(1, (self._native_thumbnail_width() - 1) // max(1, self.gridSize().width()))

    def thumbnail_visible_rows(
        self, count: int, *, scroll: int | None = None, top: int = 0, height: int | None = None,
    ) -> tuple[int, int] | None:
        grid = self._thumbnail_grid
        if grid is None:
            return None
        if scroll is None:
            scroll = self.verticalScrollBar().value()
        if height is None:
            height = self.viewport().height()
        return grid.visible_rows(count, self._thumbnail_item_height, scroll, top, height)

    def horizontalOffset(self) -> int:
        # Translate the native contents coordinate system for paint, hit
        # testing and selection together. The gutters still belong to the
        # viewport, including for background clicks and drops.
        return super().horizontalOffset() - self._thumbnail_left

    def verticalOffset(self) -> int:
        grid = self._thumbnail_grid
        return super().verticalOffset() - (grid.top if grid is not None else 0)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if (
            self._thumbnail_minimum is not None
            and not self.reflowing_thumbnail_grid
            and not self._thumbnail_layout_timer.isActive()
        ):
            self._thumbnail_layout_timer.start()

    def doItemsLayout(self) -> None:
        if self._thumbnail_minimum is None:
            super().doItemsLayout()
        else:
            self._apply_thumbnail_grid(native_layout_requested=True)

    def _apply_thumbnail_grid(self, *, native_layout_requested: bool = False) -> None:
        if self.reflowing_thumbnail_grid:
            return
        self._thumbnail_layout_timer.stop()
        old = self._thumbnail_grid
        minimum = self._thumbnail_minimum
        grid = arrange_thumbnail_grid(
            self._native_thumbnail_width(), minimum.width(), minimum.height(),
            self._thumbnail_arrangement,
        )
        model = self.model()
        count = model.rowCount() if model is not None else 0
        scroll = self.verticalScrollBar()
        region = self.thumbnail_visible_rows(count)
        anchor = None
        if old is not None and grid != old and region is not None and scroll.value() > 0:
            row = region[0]
            anchor = (row, (row // old.columns) * old.height + old.top - scroll.value())

        self.reflowing_thumbnail_grid = True
        try:
            self._thumbnail_grid = grid
            size = QSize(grid.width, grid.height)
            if self.gridSize() != size:
                self.setGridSize(size)
            if grid != old or native_layout_requested:
                super().doItemsLayout()
            viewport_size = self.viewport().size()
            left = (
                max(0, (viewport_size.width() - grid.columns * grid.width) // 2)
                if self._thumbnail_arrangement != "left" else 0
            )
            changed = grid != old or left != self._thumbnail_left or viewport_size != self._thumbnail_viewport_size
            self._thumbnail_left = left
            self._thumbnail_viewport_size = viewport_size
            if anchor is not None:
                row, y = anchor
                scroll.setValue((row // grid.columns) * grid.height + grid.top - y)
        finally:
            self.reflowing_thumbnail_grid = False
        if changed:
            self.viewport().update()
            self.thumbnailLayoutChanged.emit()

    def set_wheel_scroll_policy(
        self,
        mode: object,
        custom_rows: object,
        fixed_pixels: object = 96,
        viewport_percent: object = 50,
    ) -> None:
        self._wheel_scroll.configure(
            mode,
            custom_rows,
            fixed_pixels,
            viewport_percent,
        )

    def _announce_scroll(self, old_value, new_value):
        pair = (old_value, new_value)
        if self.reflowing_thumbnail_grid or self._announcing_scroll or pair == self._prepared_move:
            return
        self._announcing_scroll = True
        trace = self._scroll_trace
        if trace is not None:
            trace.mark('exposure.begin')
        try:
            self.scrollPreparing.emit(old_value, new_value)
            self._prepared_move = pair
        finally:
            if trace is not None:
                trace.mark('exposure.end')
            self._announcing_scroll = False

    def _remember_scroll_value(self, value):
        self._committed_scroll_value = int(value)

    def scrollContentsBy(self, dx, dy):
        # Covers direct C++ value changes (e.g. scrollTo/layout adjustment)
        # that bypass Python setValue and slider actions, before viewport copy.
        if dy:
            current = self.verticalScrollBar().value()
            self._announce_scroll(self._committed_scroll_value, current)
        super().scrollContentsBy(dx, dy)
        self._prepared_move = None

    def reset_wheel_scroll_remainder(self) -> None:
        self._wheel_scroll.reset()

    @property
    def wheel_scroll_mode(self) -> str:
        return self._wheel_scroll.mode

    @property
    def wheel_scroll_custom_rows(self) -> int:
        return self._wheel_scroll.custom_rows

    @property
    def wheel_scroll_fixed_pixels(self) -> float:
        return self._wheel_scroll.fixed_pixels

    @property
    def wheel_scroll_viewport_percent(self) -> float:
        return self._wheel_scroll.viewport_percent

    def wheelEvent(self, event: QWheelEvent) -> None:  # type: ignore[override]
        trace = self._scroll_trace
        if trace is None:
            self._handle_wheel_event(event)
            return
        trace.begin_wheel(event)
        try:
            self._handle_wheel_event(event)
        finally:
            trace.end_wheel()

    def _handle_wheel_event(self, event: QWheelEvent) -> None:
        # Pixel deltas are already device/gesture-native. Keep Qt's smooth
        # touchpad path intact and customize only vertical angle-wheel input.
        if (
            self._wheel_scroll.mode == "system"
            or not event.pixelDelta().isNull()
            or event.angleDelta().y() == 0
            or event.angleDelta().x() != 0
            or event.modifiers() != Qt.KeyboardModifier.NoModifier
        ):
            if self._wheel_scroll.mode != "system":
                self._wheel_scroll.reset()
            super().wheelEvent(event)
            return

        scrollbar = self.verticalScrollBar()
        angle_delta_y = event.angleDelta().y()
        if (
            (scrollbar.value() <= scrollbar.minimum() and angle_delta_y > 0)
            or (scrollbar.value() >= scrollbar.maximum() and angle_delta_y < 0)
        ):
            # Outward movement at either limit is discarded. Do not retain a
            # fraction that could cancel the first later wheel event inward.
            self._wheel_scroll.reset()
            event.accept()
            return

        movement = self._wheel_scroll.consume_angle_delta(
            angle_delta_y,
            self.gridSize().height(),
            self.viewport().height(),
        )
        if movement:
            previous_value = scrollbar.value()
            scrollbar.setValue(previous_value + movement)
            current_value = scrollbar.value()
            if (
                current_value - previous_value != movement
                or current_value <= scrollbar.minimum()
                or current_value >= scrollbar.maximum()
            ):
                # Discard fractions both when clipped and when this event lands
                # exactly on an endpoint; either fraction can swallow reversal.
                self._wheel_scroll.reset()
        event.accept()

    def ensure_viewport_drop_target(self) -> None:
        """Reapply drop routing after QListView replaces/configures its viewport."""
        self.viewport().setAcceptDrops(True)

    def set_drop_hover_enabled(self, enabled: bool) -> None:
        self._drop_hover_enabled = bool(enabled)
        if not self._drop_hover_enabled:
            self._clear_drop_hover()

    def is_drop_hover_index(self, index: QModelIndex) -> bool:
        return bool(
            self._drop_hover_path
            and self._path_for_index(index) == self._drop_hover_path
        )

    @property
    def drop_hover_index(self) -> QModelIndex:
        return self._index_for_path(self._drop_hover_path)

    def _set_drop_hover_index(self, index: QModelIndex) -> None:
        path = self._path_for_index(index) if self._drop_hover_enabled else None
        if path == self._drop_hover_path:
            return
        old_index = self._index_for_path(self._drop_hover_path)
        self._drop_hover_path = path
        if old_index.isValid():
            self.viewport().update(self.visualRect(old_index))
        new_index = self._index_for_path(path)
        if new_index.isValid():
            self.viewport().update(self.visualRect(new_index))

    def _clear_drop_hover(self) -> None:
        self._set_drop_hover_index(QModelIndex())

    def _accept_path_drop(self, event, index: QModelIndex) -> Qt.DropAction | None:
        resolver = self.drop_action_resolver
        if callable(resolver):
            action = resolver(index, event.modifiers(), event.source(), event.mimeData())
            if action == Qt.DropAction.IgnoreAction:
                event.ignore()
                return None
            if action in {
                Qt.DropAction.CopyAction,
                Qt.DropAction.MoveAction,
            }:
                if not event.possibleActions() & action:
                    # A copy-only external source must never acquire a move
                    # operation just because the favorite default is move.
                    if event.possibleActions() & Qt.DropAction.CopyAction:
                        action = Qt.DropAction.CopyAction
                    else:
                        event.ignore()
                        return None
                event.setDropAction(action)
                if event.dropAction() == action:
                    event.accept()
                    return action
                event.ignore()
                return None
        event.acceptProposedAction()
        return event.dropAction() if event.isAccepted() else None

    def notify_after_next_paint(self) -> None:
        self._notify_after_next_paint = True
        self.viewport().update()

    @property
    def drag_started(self) -> bool:
        return self._drag_started

    def mousePressEvent(self, event: QMouseEvent) -> None:  # type: ignore[override]
        if (
            event.button() == Qt.MouseButton.RightButton
            and self.browser_folder_gestures_enabled
        ):
            point = event.position().toPoint()
            self._suppress_folder_gesture_context_menu = False
            self._folder_gesture_right_button_down = True
            self._folder_gesture_recognizer.begin((point.x(), point.y()))
            self._folder_gesture_trail = (
                [point] if self.mouse_gesture_show_trail else []
            )
            event.accept()
            return
        self._right_pressed = self._right_select and event.button() == Qt.MouseButton.RightButton
        if self._right_pressed:
            self._suppress_folder_gesture_context_menu = False
        elif event.button() != Qt.MouseButton.LeftButton:
            super().mousePressEvent(event)
            return
        index = self.indexAt(event.position().toPoint())
        path = self._path_for_index(index)
        self._band_scroll = self.verticalScrollBar().value()
        selected_paths = self._selected_paths()
        current_path = self._path_for_index(self.currentIndex())
        self.pointer_controller.begin(
            position=event.position().toPoint(),
            global_position=event.globalPosition().toPoint(),
            modifiers=event.modifiers(),
            row=index.row() if index.isValid() else -1,
            path=path,
            was_selected=path is not None and path in selected_paths,
            selection_snapshot=selected_paths,
            current_path=current_path,
            anchor_path=self._selection_anchor_path,
        )
        self._drag_started = False
        self._hide_rubber_band()
        if path is not None and not self._right_pressed:
            self.itemPressCaptured.emit(path)
        event.accept()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # type: ignore[override]
        if (
            self._folder_gesture_right_button_down
            and self._folder_gesture_recognizer.active
            and event.buttons() & Qt.MouseButton.RightButton
        ):
            point = event.position().toPoint()
            self._folder_gesture_recognizer.update((point.x(), point.y()))
            if self.mouse_gesture_show_trail:
                self._folder_gesture_trail.append(point)
                self.viewport().update()
            event.accept()
            return
        if self._right_pressed or self._shift_band_requested():
            button = Qt.MouseButton.RightButton if self._right_pressed else Qt.MouseButton.LeftButton
            if event.buttons() & button:
                self._move_band(event.position().toPoint())
            event.accept()
            return
        if not event.buttons() & Qt.MouseButton.LeftButton:
            super().mouseMoveEvent(event)
            return
        position = event.position().toPoint()
        if not self.pointer_controller.exceeded_drag_distance(
            position,
            QApplication.startDragDistance(),
        ):
            event.accept()
            return
        if self.pointer_controller.begin_file_drag():
            self._drag_started = True
            paths = self._drag_paths_for_press()
            self.start_path_drag(paths)
            # QDrag owns the release event while exec() is running. Keep the
            # sequence cancelled so a late release can never become a click.
            self.pointer_controller.cancel()
            return
        if (
            self.pointer_controller.state
            is BrowserPointerState.PRESSED_ON_EMPTY
        ):
            # A plain blank drag is neither selection nor file drag.
            self.pointer_controller.cancel()
        event.accept()

    def _shift_band_requested(self) -> bool:
        pointer = self.pointer_controller
        return (pointer.shift_rubber_band and (self.shift_select_from_item or pointer.press_row < 0)
                and pointer.state is not BrowserPointerState.CANCELLED)

    def _move_band(self, point: QPoint, *, commit: bool = False) -> None:
        pointer = self.pointer_controller
        if pointer.exceeded_drag_distance(point, QApplication.startDragDistance()):
            if pointer.begin_rubber_band(right_drag=self._right_pressed):
                if self._right_pressed:
                    self._suppress_folder_gesture_context_menu = True
                self._rubber_band.show()
        if pointer.state is BrowserPointerState.RUBBER_BAND_SELECTING:
            self._update_rubber_band(point, commit=commit)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:  # type: ignore[override]
        if self._right_pressed and event.button() == Qt.MouseButton.RightButton:
            self._move_band(event.position().toPoint(), commit=True)
            self._right_pressed = False
            self._hide_rubber_band()
            self.pointer_controller.reset()
            event.accept()
            return
        if event.button() == Qt.MouseButton.RightButton and self._right_select:
            # A cancelled drag may still deliver its physical release.
            event.accept()
            return
        if (
            event.button() == Qt.MouseButton.RightButton
            and self._folder_gesture_right_button_down
        ):
            point = event.position().toPoint()
            pattern = self._folder_gesture_recognizer.finish(
                (point.x(), point.y())
            )
            self._folder_gesture_right_button_down = False
            self._folder_gesture_trail.clear()
            self.viewport().update()
            if pattern:
                self._suppress_folder_gesture_context_menu = True
                self.folderGestureRecognized.emit(pattern)
            event.accept()
            return
        if event.button() != Qt.MouseButton.LeftButton:
            super().mouseReleaseEvent(event)
            return
        if self._shift_band_requested():
            self._move_band(event.position().toPoint(), commit=True)
        state = self.pointer_controller.state
        press = self.pointer_controller.press
        release_index = self.indexAt(event.position().toPoint())
        release_path = self._path_for_index(release_index)
        if state is BrowserPointerState.PRESSED_ON_ITEM and press is not None:
            if press.path == release_path:
                current_index = self._index_for_path(press.path)
                if current_index.isValid():
                    self._commit_item_click(current_index, press.modifiers)
                    self.itemReleaseConfirmed.emit(press.path)
                    self.clicked.emit(current_index)
        elif state is BrowserPointerState.PRESSED_ON_EMPTY and press is not None:
            if release_path is None:
                self.clearSelection()
                self.setCurrentIndex(QModelIndex())
                self._selection_anchor_path = None
        self._hide_rubber_band()
        self.pointer_controller.reset()
        self._drag_started = False
        event.accept()

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:  # type: ignore[override]
        if event.button() != Qt.MouseButton.LeftButton:
            super().mouseDoubleClickEvent(event)
            return
        if self.pointer_controller.state in {
            BrowserPointerState.FILE_DRAGGING,
            BrowserPointerState.RUBBER_BAND_SELECTING,
            BrowserPointerState.CANCELLED,
        }:
            self.pointer_controller.cancel()
            event.accept()
            return
        index = self.indexAt(event.position().toPoint())
        path = self._path_for_index(index)
        current = self._index_for_path(path)
        if current.isValid():
            self._select_only(current)
            self.doubleClicked.emit(current)
            self.activated.emit(current)
        self.pointer_controller.cancel()
        event.accept()

    def focusOutEvent(self, event: QFocusEvent) -> None:  # type: ignore[override]
        if self._right_pressed or self._shift_band_requested():
            self.cancel_interaction()
        self._cancel_folder_gesture()
        self._hide_rubber_band()
        self.pointer_controller.reset()
        self._drag_started = False
        super().focusOutEvent(event)

    def keyPressEvent(self, event: QKeyEvent) -> None:  # type: ignore[override]
        if (
            event.key() in {Qt.Key.Key_Return, Qt.Key.Key_Enter}
            and event.modifiers() == Qt.KeyboardModifier.NoModifier
            and self.currentIndex().isValid()
        ):
            self.enterActivated.emit(self.currentIndex())
            self.activated.emit(self.currentIndex())
            event.accept()
            return
        super().keyPressEvent(event)

    def startDrag(self, _supported_actions) -> None:  # noqa: N802
        """Disable QListView's competing source-drag implementation."""

    def start_path_drag(self, paths: tuple[str, ...] | None = None) -> bool:
        current_paths = paths if paths is not None else self._selected_paths()
        if not current_paths:
            return False
        return self._execute_path_drag(current_paths)

    def _execute_path_drag(self, paths: tuple[str, ...]) -> bool:
        drag = QDrag(self)
        drag.setMimeData(FileDragController.mime_data(paths))
        drag.exec(
            Qt.DropAction.CopyAction | Qt.DropAction.MoveAction,
            Qt.DropAction.CopyAction,
        )
        return True

    def _commit_item_click(
        self,
        index: QModelIndex,
        modifiers: Qt.KeyboardModifier,
    ) -> None:
        if modifiers & Qt.KeyboardModifier.ControlModifier:
            selection = self.selectionModel()
            flag = (
                QItemSelectionModel.SelectionFlag.Deselect
                if selection.isSelected(index)
                else QItemSelectionModel.SelectionFlag.Select
            )
            selection.select(index, flag)
            selection.setCurrentIndex(
                index,
                QItemSelectionModel.SelectionFlag.NoUpdate,
            )
            self._selection_anchor_path = self._path_for_index(index)
            return
        if modifiers & Qt.KeyboardModifier.ShiftModifier:
            self._select_range_to(index)
            return
        self._select_only(index)
        self._selection_anchor_path = self._path_for_index(index)

    def _select_only(self, index: QModelIndex) -> None:
        selection = self.selectionModel()
        selection.select(
            index,
            QItemSelectionModel.SelectionFlag.ClearAndSelect,
        )
        selection.setCurrentIndex(
            index,
            QItemSelectionModel.SelectionFlag.NoUpdate,
        )

    def _select_range_to(self, index: QModelIndex) -> None:
        anchor = self._index_for_path(self._selection_anchor_path)
        if not anchor.isValid():
            anchor = self.currentIndex() if self.currentIndex().isValid() else index
        first, last = sorted((anchor.row(), index.row()))
        selection = QItemSelection(
            self.model().index(first, 0),
            self.model().index(last, 0),
        )
        selection_model = self.selectionModel()
        selection_model.select(
            selection,
            QItemSelectionModel.SelectionFlag.ClearAndSelect,
        )
        selection_model.setCurrentIndex(
            index,
            QItemSelectionModel.SelectionFlag.NoUpdate,
        )
        if self._selection_anchor_path is None:
            self._selection_anchor_path = self._path_for_index(anchor)

    def _drag_paths_for_press(self) -> tuple[str, ...]:
        press = self.pointer_controller.press
        if press is None or press.path is None:
            return ()
        candidates = (
            press.selection_snapshot if press.was_selected else (press.path,)
        )
        resolved: list[tuple[int, str]] = []
        for path in candidates:
            index = self._index_for_path(path)
            if index.isValid():
                resolved.append((index.row(), path))
        resolved.sort()
        paths = tuple(path for _row, path in resolved)
        pressed_index = self._index_for_path(press.path)
        if not press.was_selected and pressed_index.isValid():
            self._select_only(pressed_index)
            self._selection_anchor_path = press.path
        return paths

    def _update_rubber_band(self, position: QPoint, *, commit: bool = False) -> None:
        press = self.pointer_controller.press
        model = self.model()
        if press is None or model is None:
            return
        origin = QPoint(press.position)
        origin.setY(origin.y() + self._band_scroll - self.verticalScrollBar().value())
        rectangle = QRect(origin, position).normalized()
        self._rubber_band.setGeometry(rectangle)
        hits = [
            row for row in self._rubber_band_candidate_rows(rectangle)
            if self.visualRect(model.index(row, 0)).intersects(rectangle)
        ]
        additive = press.modifiers & (Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier)
        rows = set(hits)
        if not self._right_pressed or additive:
            rows.update(self._snapshot_rows(press.selection_snapshot))
        self._select_band_rows(rows)
        if commit:
            # Prefer the endpoint, then the nearest hit when releasing in a gap.
            index = self.indexAt(position)
            if hits and index.row() not in hits:
                row = min(hits, key=lambda r: (
                    self.visualRect(model.index(r, 0)).center() - position
                ).manhattanLength())
                index = model.index(row, 0)
            elif not hits:
                index = self._index_for_path(press.current_path)
                if index.row() not in rows:
                    index = model.index(min(rows), 0) if rows else QModelIndex()
            self._selection_anchor_path = self._path_for_index(index)
            self.selectionModel().setCurrentIndex(index, QItemSelectionModel.SelectionFlag.NoUpdate)

    def _snapshot_rows(self, paths: tuple[str, ...]) -> set[int]:
        return {index.row() for path in paths if (index := self._index_for_path(path)).isValid()}

    def _select_band_rows(self, rows: set[int]) -> None:
        selection = self.selectionModel()
        if rows == {index.row() for index in selection.selectedIndexes()}:
            return
        # Publish the whole rectangle in one change, coalescing adjacent rows.
        model = self.model()
        ranges = QItemSelection()
        for row in sorted(rows):
            if row - 1 not in rows:
                first = row
            if row + 1 not in rows:
                ranges.select(model.index(first, 0), model.index(row, 0))
        selection.select(ranges, QItemSelectionModel.SelectionFlag.ClearAndSelect)

    def _rubber_band_candidate_rows(self, rectangle: QRect) -> range:
        model = self.model()
        if model is None:
            return range(0)
        row_count = model.rowCount()
        if self._thumbnail_grid is not None:
            region = self.thumbnail_visible_rows(row_count, top=rectangle.top(), height=rectangle.height())
            return range(region[0], region[1] + 1) if region is not None else range(0)
        grid = self.gridSize()
        if (
            self.viewMode() is not QListView.ViewMode.IconMode
            or self.flow() is not QListView.Flow.LeftToRight
            or grid.width() <= 0
            or grid.height() <= 0
        ):
            return range(row_count)
        columns = self.thumbnail_columns()
        content_top = rectangle.top() + self.verticalScrollBar().value()
        content_bottom = rectangle.bottom() + self.verticalScrollBar().value()
        first_grid_row = max(0, content_top // grid.height() - 1)
        last_grid_row = max(first_grid_row, content_bottom // grid.height() + 1)
        first = min(row_count, first_grid_row * columns)
        last = min(row_count, (last_grid_row + 1) * columns)
        return range(first, last)

    def _hide_rubber_band(self) -> None:
        self._rubber_band.hide()
        self._rubber_band.setGeometry(QRect())

    def _selected_paths(self) -> tuple[str, ...]:
        output: list[tuple[int, str]] = []
        for index in self.selectedIndexes():
            path = self._path_for_index(index)
            if path is not None:
                output.append((index.row(), path))
        output.sort()
        return tuple(path for _row, path in output)

    def _path_for_index(self, index: QModelIndex) -> str | None:
        model = self.model()
        if model is None or not index.isValid():
            return None
        value = index.data(getattr(model, "PathRole", Qt.ItemDataRole.UserRole))
        return str(value) if value else None

    def _index_for_path(self, path: str | None) -> QModelIndex:
        model = self.model()
        if model is None or not path:
            return QModelIndex()
        row_for_path = getattr(model, "row_for_path", None)
        if callable(row_for_path):
            row = int(row_for_path(path))
            return model.index(row, 0) if row >= 0 else QModelIndex()
        for row in range(model.rowCount()):
            index = model.index(row, 0)
            if self._path_for_index(index) == path:
                return index
        return QModelIndex()

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:  # type: ignore[override]
        if self.drag_paths.hover(event.mimeData(), entering=True):
            self._drop_in_progress = True
            index = self.indexAt(event.position().toPoint())
            self._set_drop_hover_index(index)
            self._debug_drop("dragEnter", event, accepted=True)
            if self._accept_path_drop(event, index) is None:
                self._clear_drop_hover()
            return
        self._clear_drop_hover()
        self._debug_drop("dragEnter", event, accepted=False)
        event.ignore()

    def dragMoveEvent(self, event) -> None:  # type: ignore[override]
        if self.drag_paths.hover(event.mimeData()):
            index = self.indexAt(event.position().toPoint())
            self._set_drop_hover_index(index)
            if self._accept_path_drop(event, index) is None:
                self._clear_drop_hover()
            return
        self._clear_drop_hover()
        event.ignore()

    def dragLeaveEvent(self, event: QDragLeaveEvent) -> None:  # type: ignore[override]
        self.drag_paths.clear()
        self._drop_in_progress = False
        self._clear_drop_hover()
        event.accept()

    def dropEvent(self, event: QDropEvent) -> None:  # type: ignore[override]
        self.drag_paths.clear()
        paths = paths_from_mime_data(event.mimeData())
        self._drop_in_progress = False
        index: QModelIndex = self.indexAt(event.position().toPoint())
        self._clear_drop_hover()
        if not paths:
            self._debug_drop("drop", event, accepted=False)
            event.ignore()
            return
        source = event.source()
        internal = bool(
            is_internal_path_mime(event.mimeData())
            and source in {self, self.viewport()}
        )
        self._debug_drop(
            "drop",
            event,
            accepted=True,
            internal=internal,
            path_count=len(paths),
        )
        action = self._accept_path_drop(event, index)
        if action is None:
            return
        self.paths_dropped.emit(
            paths,
            index,
            event.modifiers(),
            self if internal else source,
        )
        self.resolved_paths_dropped.emit(
            paths, index, event.modifiers(), self if internal else source, action,
        )

    @property
    def drop_in_progress(self) -> bool:
        return self._drop_in_progress

    def paintEvent(self, event: QPaintEvent) -> None:  # type: ignore[override]
        trace = self._scroll_trace
        if trace is not None:
            trace.mark('paint.begin')
        try:
            self._paint_viewport(event)
        finally:
            if trace is not None:
                trace.mark('paint.end')

    def _paint_viewport(self, event: QPaintEvent) -> None:
        trace = self._scroll_trace
        if trace is not None:
            trace.mark('paint.restore.begin')
        self.paintStarting.emit()
        if trace is not None:
            trace.mark('paint.restore.end')
            trace.mark('paint.qt.begin')
        super().paintEvent(event)
        if trace is not None:
            trace.mark('paint.qt.end')
        if (
            self.mouse_gesture_show_trail
            and self.browser_folder_gestures_enabled
            and self._folder_gesture_right_button_down
            and self._folder_gesture_recognizer.pattern
            and len(self._folder_gesture_trail) >= 2
        ):
            painter = QPainter(self.viewport())
            draw_gesture_trail(painter, self._folder_gesture_trail)
        if self._notify_after_next_paint:
            self._notify_after_next_paint = False
            self.paintCompleted.emit()

    def set_folder_gesture_options(
        self,
        *,
        enabled: bool,
        show_trail: bool,
        min_distance: int,
        right_select: bool = False,
    ) -> None:
        if right_select != self._right_select:
            self.cancel_interaction()
            self._right_select = right_select
        enabled = enabled and not right_select
        policy = (bool(enabled), max(12, min(200, int(min_distance))))
        changed = policy != (self.browser_folder_gestures_enabled, self.mouse_gesture_min_distance)
        if changed:
            self._cancel_folder_gesture()
        self.browser_folder_gestures_enabled = bool(enabled)
        self.mouse_gesture_show_trail = bool(show_trail)
        self.mouse_gesture_min_distance = max(
            12,
            min(200, int(min_distance)),
        )
        if changed:
            self._folder_gesture_recognizer = MouseGestureRecognizer(
                max(self.mouse_gesture_min_distance, QApplication.startDragDistance()),
                axis_dominance_ratio=1.2,
            )
        if not self.mouse_gesture_show_trail:
            self._folder_gesture_trail.clear()
        self.viewport().update()

    @property
    def folder_gesture_in_progress(self) -> bool:
        return (
            self._folder_gesture_right_button_down
            and bool(self._folder_gesture_recognizer.pattern)
        )

    def has_active_interaction(self) -> bool:
        """Return whether a pointer or folder-gesture sequence can be cancelled."""

        if (
            self._folder_gesture_right_button_down
            or self._folder_gesture_recognizer.active
            or self._folder_gesture_trail
        ):
            return True
        return self.pointer_controller.state in {
            BrowserPointerState.PRESSED_ON_ITEM,
            BrowserPointerState.PRESSED_ON_EMPTY,
            BrowserPointerState.FILE_DRAGGING,
            BrowserPointerState.RUBBER_BAND_SELECTING,
        }

    def cancel_interaction(self, *, restore_selection: bool = True) -> bool:
        """Roll back a selection preview unless the listing is being replaced."""

        if not self.has_active_interaction():
            return False
        press = self.pointer_controller.press
        if self._right_pressed:
            self._suppress_folder_gesture_context_menu = True
        if (restore_selection and press is not None
                and self.pointer_controller.state is BrowserPointerState.RUBBER_BAND_SELECTING):
            self._select_band_rows(self._snapshot_rows(press.selection_snapshot))
            self._selection_anchor_path = press.anchor_path
            self.selectionModel().setCurrentIndex(
                self._index_for_path(press.current_path), QItemSelectionModel.SelectionFlag.NoUpdate,
            )
        self._cancel_folder_gesture()
        if self.pointer_controller.state is not BrowserPointerState.IDLE:
            self._hide_rubber_band()
            self.pointer_controller.cancel()
            self._drag_started = False
        return True

    @property
    def folder_gesture_trail(self) -> tuple[QPoint, ...]:
        return tuple(self._folder_gesture_trail)

    def consume_folder_gesture_context_menu_suppression(self) -> bool:
        suppressed = self._suppress_folder_gesture_context_menu
        self._suppress_folder_gesture_context_menu = False
        return suppressed

    def _cancel_folder_gesture(self) -> None:
        self._right_pressed = False
        changed = (
            self._folder_gesture_right_button_down
            or self._folder_gesture_recognizer.active
            or bool(self._folder_gesture_trail)
        )
        self._folder_gesture_right_button_down = False
        self._folder_gesture_recognizer.cancel()
        self._folder_gesture_trail.clear()
        if changed:
            self.viewport().update()

    def eventFilter(self, watched, event) -> bool:  # type: ignore[override]
        return super().eventFilter(watched, event)

    def viewportEvent(self, event) -> bool:  # type: ignore[override]
        event_type = event.type()
        if event_type == QEvent.Type.DragEnter:
            self.dragEnterEvent(event)
            return event.isAccepted()
        if event_type == QEvent.Type.DragMove:
            self.dragMoveEvent(event)
            return event.isAccepted()
        if event_type == QEvent.Type.DragLeave:
            self.dragLeaveEvent(event)
            return True
        if event_type == QEvent.Type.Drop:
            self.dropEvent(event)
            return event.isAccepted()
        return super().viewportEvent(event)

    @staticmethod
    def _debug_drop(
        name: str,
        event,
        *,
        accepted: bool,
        internal: bool | None = None,
        path_count: int | None = None,
    ) -> None:
        logger = logging.getLogger("nivisviewer.browser_drop")
        if not logger.isEnabledFor(logging.DEBUG):
            return
        mime = event.mimeData()
        logger.debug(
            "%s receiver=ExplorerListView.viewport formats=%s internal=%s "
            "paths=%s position=%s accepted=%s",
            name,
            tuple(mime.formats()),
            internal,
            path_count,
            event.position().toPoint(),
            accepted,
        )


class PathDropTreeView(QTreeView):
    paths_dropped = Signal(object, object, object, object)
    resolved_paths_dropped = Signal(object, object, object, object, object)
    navigationConfirmed = Signal(QModelIndex)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.pointer_controller = FolderTreePointerController()
        self.drag_paths = DragPaths()
        self._item_tooltips = ItemTooltipController(self)
        self._drop_hover_index = QModelIndex()
        self._shift_favorite_drop_enabled = False
        self._sidebar_file_operations_disabled = False
        self.shift_favorite_candidate_resolver = None
        self.sidebar_add_candidate_resolver = None
        self.setAcceptDrops(True)
        self.viewport().setAcceptDrops(True)
        self.setAutoExpandDelay(-1)

    def set_shift_favorite_drop_enabled(self, enabled: bool) -> None:
        self._shift_favorite_drop_enabled = bool(enabled)

    def set_sidebar_file_operations_disabled(self, disabled: bool) -> None:
        self._sidebar_file_operations_disabled = bool(disabled)

    def _accept_tree_drop(self, event) -> bool:
        if self._sidebar_file_operations_disabled:
            if not self._sidebar_add_candidate(event):
                event.ignore()
                return False
        if self._sidebar_file_operations_disabled or self._shift_favorite_candidate(event):
            if not event.possibleActions() & Qt.DropAction.CopyAction:
                event.ignore()
                return False
            event.setDropAction(Qt.DropAction.CopyAction)
            if event.dropAction() != Qt.DropAction.CopyAction:
                event.ignore()
                return False
            event.accept()
            return True
        event.acceptProposedAction()
        return event.isAccepted()

    def _shift_favorite_candidate(self, event) -> bool:
        if not (self._shift_favorite_drop_enabled
                and event.modifiers() & Qt.KeyboardModifier.ShiftModifier):
            return False
        resolver = self.shift_favorite_candidate_resolver
        return not callable(resolver) or bool(
            resolver(self.drag_paths.resolve(event.mimeData()), event.source())
        )

    def _sidebar_add_candidate(self, event) -> bool:
        resolver = self.sidebar_add_candidate_resolver
        return callable(resolver) and bool(resolver(
            self.drag_paths.resolve(event.mimeData()), event.modifiers(), event.source(),
        ))

    def mousePressEvent(self, event: QMouseEvent) -> None:  # type: ignore[override]
        if event.button() != Qt.MouseButton.LeftButton:
            super().mousePressEvent(event)
            return
        index = self.indexAt(event.position().toPoint())
        path = self._path_for_index(index)
        self.pointer_controller.begin(
            path,
            event.position().toPoint(),
            disclosure=self._is_disclosure_position(index, event.position().toPoint()),
        )
        event.accept()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # type: ignore[override]
        if event.buttons() & Qt.MouseButton.LeftButton:
            self.pointer_controller.moved(
                event.position().toPoint(),
                QApplication.startDragDistance(),
            )
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:  # type: ignore[override]
        if event.button() != Qt.MouseButton.LeftButton:
            super().mouseReleaseEvent(event)
            return
        index = self.indexAt(event.position().toPoint())
        path = self._path_for_index(index)
        press = self.pointer_controller.press
        if (
            press is not None
            and press.disclosure
            and press.path == path
            and self.pointer_controller.state is FolderTreePointerState.PRESSED
            and (event.position().toPoint() - press.position).manhattanLength()
            < QApplication.startDragDistance()
        ):
            if index.isValid():
                self.setExpanded(index, not self.isExpanded(index))
            self.pointer_controller.reset()
            event.accept()
            return
        confirmed = self.pointer_controller.confirm_release(
            path,
            event.position().toPoint(),
            QApplication.startDragDistance(),
        )
        if confirmed is not None:
            resolved = self._index_for_path(confirmed)
            if resolved.isValid():
                self.setCurrentIndex(resolved)
                self.clicked.emit(resolved)
                self.navigationConfirmed.emit(resolved)
        event.accept()

    def keyPressEvent(self, event: QKeyEvent) -> None:  # type: ignore[override]
        if (
            event.key() in {Qt.Key.Key_Return, Qt.Key.Key_Enter}
            and event.modifiers() == Qt.KeyboardModifier.NoModifier
            and self.currentIndex().isValid()
        ):
            self.navigationConfirmed.emit(self.currentIndex())
            event.accept()
            return
        super().keyPressEvent(event)

    def focusOutEvent(self, event: QFocusEvent) -> None:  # type: ignore[override]
        self.pointer_controller.reset()
        super().focusOutEvent(event)

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:  # type: ignore[override]
        if self.drag_paths.hover(event.mimeData(), entering=True):
            self._accept_tree_drop(event)
        else:
            event.ignore()

    def dragMoveEvent(self, event) -> None:  # type: ignore[override]
        if self.drag_paths.hover(event.mimeData()):
            self._drop_hover_index = self.indexAt(event.position().toPoint())
            self.viewport().update()
            self._accept_tree_drop(event)
        else:
            self._clear_drop_hover()
            event.ignore()

    def dragLeaveEvent(self, event: QDragLeaveEvent) -> None:  # type: ignore[override]
        self.drag_paths.clear()
        self._clear_drop_hover()
        event.accept()

    def dropEvent(self, event: QDropEvent) -> None:  # type: ignore[override]
        self.drag_paths.clear()
        paths = paths_from_mime_data(event.mimeData())
        index = self.indexAt(event.position().toPoint())
        self._clear_drop_hover()
        shift_add = self._shift_favorite_candidate(event) or (
            self._sidebar_file_operations_disabled and self._sidebar_add_candidate(event)
        )
        if not paths or (not index.isValid() and not shift_add):
            event.ignore()
            return
        if not self._accept_tree_drop(event):
            return
        self.paths_dropped.emit(paths, index, event.modifiers(), event.source())
        self.resolved_paths_dropped.emit(
            paths, index, event.modifiers(), event.source(), event.dropAction(),
        )

    def paintEvent(self, event: QPaintEvent) -> None:  # type: ignore[override]
        super().paintEvent(event)
        if not self._drop_hover_index.isValid():
            return
        rectangle = self.visualRect(self._drop_hover_index).adjusted(1, 1, -2, -2)
        painter = QPainter(self.viewport())
        painter.setPen(QPen(QColor("#2b78d0"), 2))
        painter.setBrush(QColor(43, 120, 208, 36))
        painter.drawRect(rectangle)

    def set_programmatic_sync(self, applying: bool) -> None:
        if applying:
            self.pointer_controller.begin_programmatic_sync()
        else:
            self.pointer_controller.end_programmatic_sync()

    def _clear_drop_hover(self) -> None:
        if self._drop_hover_index.isValid():
            self._drop_hover_index = QModelIndex()
            self.viewport().update()

    def _path_for_index(self, index: QModelIndex) -> str:
        model = self.model()
        file_path = getattr(model, "filePath", None)
        if model is None or not index.isValid() or not callable(file_path):
            return ""
        return str(file_path(index))

    def _index_for_path(self, path: str) -> QModelIndex:
        model = self.model()
        index_for_path = getattr(model, "index", None)
        if model is None or not callable(index_for_path):
            return QModelIndex()
        return index_for_path(path)

    def _is_disclosure_position(self, index: QModelIndex, position: QPoint) -> bool:
        if not index.isValid() or not self.model().hasChildren(index):
            return False
        item_rect = self.visualRect(index)
        branch_right = item_rect.left()
        branch_left = max(0, branch_right - self.indentation())
        return branch_left <= position.x() < branch_right
