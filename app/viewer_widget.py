from __future__ import annotations

from .i18n import tr


from collections import OrderedDict
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field, replace
import math
from time import monotonic

from PySide6.QtCore import (
    QEvent,
    QPoint,
    QPointF,
    QRect,
    QRectF,
    QSize,
    QThreadPool,
    QTimer,
    Qt,
    Signal,
)
from PySide6.QtGui import (
    QColor,
    QCloseEvent,
    QContextMenuEvent,
    QImage,
    QMouseEvent,
    QPainter,
    QPen,
    QPixmap,
    QResizeEvent,
    QTransform,
    QWheelEvent,
)
from PySide6.QtWidgets import QWidget
from typing import TYPE_CHECKING

from .image_work_coordinator import ImageWorkCoordinator, ImageWorkPriority
from .mouse_gesture import MouseGestureRecognizer
from .gesture_trail import draw_gesture_trail
from .page_model import DisplaySpread
from .viewer_canvas_pointer import (
    ViewerCanvasPointerController,
    ViewerCanvasPointerState,
)
from .viewer_filter_render import ViewerFilterProjection
from .viewer_render import (
    ViewerRenderKey,
    ViewerRenderResult,
    ViewerRenderTask,
    normalize_downscale_algorithm,
    normalize_resampling_mode,
    normalize_upscale_algorithm,
    resampling_policy_for_legacy_mode,
)
from .animated_display import AnimatedDisplaySlot, DISPLAY_FRAME_CACHE_BYTES
from . import animated_magnifier
from .animated_magnifier import AnimatedMagnifierJob, fits_frame_memory_limit, magnified_frames_bytes
if TYPE_CHECKING:
    from .animated_image import AnimatedImage
from .viewer_presentation_state import (
    PresentationSurface,
    PresentationSurfaceMode,
)


_MAX_EXACT_RENDER_PIXELS = 64 * 1024 * 1024
_MAX_MAGNIFIER_ARTIFACT_PIXELS = 32 * 1024 * 1024
_MAX_MAGNIFIER_CACHE_BYTES = 160 * 1024 * 1024


@dataclass
class ViewerImage:
    page_index: int
    image_id: str
    pixmap: QPixmap | None
    original_size: tuple[int, int] | None
    error: str | None = None
    loading: bool = False
    rendered_size: tuple[int, int] | None = None
    pre_rotated: bool = False
    qimage: QImage | None = None
    source_generation: int = 0
    source_identity: str = ""
    split_range: tuple[int, int, int, int] | None = None
    display_prepared: bool = False
    source_is_preview: bool = False
    is_vector: bool = False
    # Animated GIF/WebP/PNG playback source; ``pixmap`` stays the prepared
    # first frame used before frames are decoded and for the magnifier.
    animation: AnimatedImage | None = None


# Never repaint an animation faster than this, even for 1/150 s frames.
_ANIMATION_MIN_REPAINT_SECONDS = 1.0 / 150.0
# Re-check soon when the wanted frame is still decoding in the background.
_ANIMATION_DECODE_POLL_SECONDS = 0.016


@dataclass(frozen=True)
class ViewerFrameCommit:
    """A complete Widget frame swap and its originating request token.

    The token is deliberately opaque to ``ViewerWidget``.  Presentation
    semantics belong to ``ViewerPresentationState``; the Widget only reports
    that every logical slot was replaced in one canvas transaction.
    """

    frame_token: object | None
    widget_frame_serial: int
    spread_identity: tuple[tuple[int, str], ...]
    page_indexes: tuple[int, ...]
    image_ids: tuple[str, ...]
    failed_page_indexes: tuple[int, ...]


@dataclass(frozen=True)
class SpreadLayout:
    scale: float
    scales: tuple[float, ...]
    content_size: QSize
    rects: tuple[QRect, ...]
    effective_gap: int


@dataclass
class ViewTransform:
    """Viewport-only state kept separate from display artifact generation."""

    zoom_factor: float = 1.0
    pan_offset: QPoint = field(default_factory=QPoint)
    zoom_anchor: QPointF | None = None
    viewport_physical_size: QSize = field(default_factory=QSize)
    display_unit_physical_bounds: QSize = field(default_factory=QSize)
    rotation: int = 0
    device_pixel_ratio: float = 1.0
    generation: int = 0


@dataclass
class _PendingDisplay:
    spread: DisplaySpread
    images: tuple[ViewerImage, ...]
    keys: tuple[ViewerRenderKey | None, ...]
    generation: int
    request_generation: int
    failed_keys: dict[ViewerRenderKey, str]
    frame_token: object | None = None


@dataclass(frozen=True)
class PreparedDisplayUnitKey:
    spread_identity: tuple[tuple[int, str], ...]
    image_ids: tuple[str, ...]
    render_keys: tuple[ViewerRenderKey | None, ...]
    layout_generation: int


@dataclass(frozen=True)
class _PreparedDisplayUnit:
    spread: DisplaySpread
    images: tuple[ViewerImage, ...]
    render_keys: tuple[ViewerRenderKey | None, ...]


@dataclass
class _PreparedUnitRequest:
    key: PreparedDisplayUnitKey
    spread: DisplaySpread
    images: tuple[ViewerImage, ...]
    sources: tuple[QImage | None, ...]
    priority: int
    protected: bool
    failed_keys: set[ViewerRenderKey]


def calculate_spread_layout(
    image_sizes: list[tuple[int, int]] | tuple[tuple[int, int], ...],
    viewport_size: tuple[int, int],
    *,
    fit_mode: str = "fit_window",
    manual_zoom: float = 1.0,
    gap: int = 0,
    join_spread_pages: bool = False,
    spread_is_single: bool = False,
    horizontal_alignment: str = "center",
    pan: tuple[int, int] = (0, 0),
) -> SpreadLayout:
    """Calculate spread geometry without requiring a QWidget."""
    if not image_sizes:
        return SpreadLayout(1.0, (), QSize(0, 0), (), 0)

    widths = [max(1, int(width)) for width, _height in image_sizes]
    heights = [max(1, int(height)) for _width, height in image_sizes]
    viewport_width = max(1, int(viewport_size[0]))
    viewport_height = max(1, int(viewport_size[1]))
    effective_gap = (
        0
        if join_spread_pages and len(image_sizes) == 2 and not spread_is_single
        else max(0, int(gap)) if len(image_sizes) > 1 else 0
    )
    width_for_images = max(1, viewport_width - effective_gap * (len(widths) - 1))
    total_width = sum(widths)
    max_height = max(heights)
    fit_width_scale = max(0.01, width_for_images / total_width)
    fit_height_scale = max(0.01, viewport_height / max_height)

    independent_fit = len(image_sizes) == 2 and fit_mode in {
        "fit_window",
        "fit_no_upscale",
        "fit_width",
        "fit_height",
    }
    if independent_fit:
        left_slot_width = width_for_images // 2
        slot_widths = (
            max(1, left_slot_width),
            max(1, width_for_images - left_slot_width),
        )
        scales_list: list[float] = []
        for width, height, slot_width in zip(widths, heights, slot_widths):
            fit_slot_width = max(0.01, slot_width / width)
            fit_slot_height = max(0.01, viewport_height / height)
            page_scale = min(fit_slot_width, fit_slot_height)
            if fit_mode == "fit_no_upscale":
                page_scale = min(1.0, page_scale)
            scales_list.append(page_scale)
        scales = tuple(scales_list)
        target_widths = [
            max(1, round(width * page_scale))
            for width, page_scale in zip(widths, scales)
        ]
        target_heights = [
            max(1, round(height * page_scale))
            for height, page_scale in zip(heights, scales)
        ]
        pan_x, pan_y = int(pan[0]), int(pan[1])
        rects: list[QRect] = []
        slot_x = pan_x
        for index, (target_width, target_height, slot_width) in enumerate(zip(
            target_widths,
            target_heights,
            slot_widths,
        )):
            x = (
                slot_x + slot_width - target_width
                if index == 0
                else slot_x
            )
            y = (viewport_height - target_height) // 2 + pan_y
            rects.append(QRect(x, y, target_width, target_height))
            slot_x += slot_width + effective_gap
        return SpreadLayout(
            scale=scales[0],
            scales=scales,
            content_size=QSize(viewport_width, max(target_heights)),
            rects=tuple(rects),
            effective_gap=effective_gap,
        )

    if fit_mode == "actual_size":
        scale = 1.0
    elif fit_mode == "manual_zoom":
        scale = min(8.0, max(0.05, float(manual_zoom)))
    elif fit_mode == "fit_no_upscale":
        scale = min(1.0, fit_width_scale, fit_height_scale)
    elif fit_mode == "fit_width":
        scale = fit_width_scale
    elif fit_mode == "fit_height":
        scale = fit_height_scale
    else:
        scale = min(fit_width_scale, fit_height_scale)

    target_widths = [max(1, round(width * scale)) for width in widths]
    target_heights = [max(1, round(height * scale)) for height in heights]
    content_width = sum(target_widths) + effective_gap * (len(target_widths) - 1)
    content_height = max(target_heights)
    pan_x, pan_y = int(pan[0]), int(pan[1])
    if horizontal_alignment == "left":
        origin_x = pan_x
    elif horizontal_alignment == "right":
        origin_x = viewport_width - content_width + pan_x
    else:
        origin_x = (viewport_width - content_width) // 2 + pan_x
    origin_y = (viewport_height - content_height) // 2 + pan_y

    rects: list[QRect] = []
    x = origin_x
    for width, height in zip(target_widths, target_heights):
        y = origin_y + (content_height - height) // 2
        rects.append(QRect(x, y, width, height))
        x += width + effective_gap
    return SpreadLayout(
        scale=scale,
        scales=tuple(scale for _size in image_sizes),
        content_size=QSize(content_width, content_height),
        rects=tuple(rects),
        effective_gap=effective_gap,
    )


class ViewerWidget(QWidget):
    nextRequested = Signal()
    previousRequested = Signal()
    # QInputEvent.timestamp() is quint64 milliseconds.  A Qt ``int`` signal
    # overflows after roughly 24.9 days of system uptime on Windows.
    wheelInputObserved = Signal(object)
    wheelSequenceFinished = Signal()
    zoomChanged = Signal(float)
    fullscreenToggleRequested = Signal()
    leftSideClicked = Signal()
    rightSideClicked = Signal()
    imageLeftClicked = Signal()
    contextMenuRequested = Signal(QPoint)
    gestureRecognized = Signal(str)
    extraMouseButtonPressed = Signal(str)
    viewportChanged = Signal()
    contentPainted = Signal(object)
    magnifierPdfResolutionRequested = Signal(int, QSize)
    magnifierSourceResolutionRequested = Signal(int, QSize)
    magnifierCancelled = Signal()
    displayCommitted = Signal(object)
    frameCommitted = Signal(object)
    renderCacheChanged = Signal()
    renderWorkFinished = Signal(object, bool)
    framePainted = Signal(int, object)

    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        image_work_coordinator: ImageWorkCoordinator | None = None,
    ) -> None:
        super().__init__(parent)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMouseTracking(True)

        self.background_color = QColor("#000000")
        self.fit_mode = "fit_window"
        self.manual_zoom = 1.0
        self._view_transform = ViewTransform()
        self.gap = 24
        self.join_spread_pages = False
        self.rotation_angle = 0
        self.smooth_scaling = True
        self.horizontal_alignment = "center"
        self.magnifier_zoom = 2.0
        self.magnifier_allow_outside_image = True
        self.magnifier_size = 220
        self.resampling_mode = "standard"
        self.magnifier_resampling_mode = "high_quality"
        self.viewer_downscale_algorithm = "auto"
        self.viewer_upscale_algorithm = "auto"
        self.magnifier_downscale_algorithm = "sharp"
        self.magnifier_upscale_algorithm = "lanczos"
        self._use_explicit_resampling_policy = False

        self._spread = DisplaySpread(0, tuple(), True)
        self._images: list[ViewerImage] = []
        self._presentation_surface = PresentationSurface(
            PresentationSurfaceMode.EMPTY,
            0,
        )
        self._pan = QPoint(0, 0)
        self._drag_start: QPoint | None = None
        self._press_position: QPoint | None = None
        self._canvas_press_side: str | None = None
        self._pending_canvas_click_side: str | None = None
        self._pending_canvas_click_global = QPoint()
        self._canvas_side_click_enabled = True
        self._drag_origin = QPoint(0, 0)
        self._mouse_pos: QPoint | None = None
        self._last_draw_layout: list[tuple[QRect, QPixmap]] = []
        self._last_image_layout: list[tuple[QRect, ViewerImage, QPixmap]] = []
        self._render_generation = 0
        self._render_pool = QThreadPool(self)
        self._render_pool.setMaxThreadCount(1)
        self.image_filter_projection = ViewerFilterProjection(self, self._render_pool)
        self._filter_notice_text = ""
        self._filter_notice_timer = QTimer(self)
        self._filter_notice_timer.setSingleShot(True)
        self._filter_notice_timer.timeout.connect(self._clear_filter_notice)
        self._render_coordinator = image_work_coordinator
        self._render_pending: dict[ViewerRenderKey, int] = {}
        self._render_tasks: set[ViewerRenderTask] = set()
        self._local_render_tasks: set[ViewerRenderTask] = set()
        self._render_task_by_key: dict[ViewerRenderKey, ViewerRenderTask] = {}
        self._render_priorities: dict[ViewerRenderKey, int] = {}
        self._render_cache: OrderedDict[ViewerRenderKey, QPixmap] = OrderedDict()
        self._last_rendered_by_image: dict[str, QPixmap] = {}
        self._render_cache_limit = 12
        self._render_cache_byte_limit = 256 * 1024 * 1024
        self._pending_display: _PendingDisplay | None = None
        self._display_request_generation = 0
        self._presentation_frame_serial = 0
        self._direct_display_mode = False
        self._direct_frame_serial = 0
        self._direct_current_frame_serial = 0
        self._direct_current_frame_token: object | None = None
        # A viewport-only repaint (magnifier motion or manual pan) is not a
        # newly presented page.  Keep the expensive after-paint projection
        # boundary tied to one completed frame commit instead of emitting it
        # for every pointer move.
        self._content_paint_ack_pending = False
        self._prepared_units: OrderedDict[
            PreparedDisplayUnitKey,
            _PreparedDisplayUnit,
        ] = OrderedDict()
        self._prepared_requests: dict[
            PreparedDisplayUnitKey,
            _PreparedUnitRequest,
        ] = {}
        self._prepared_unit_priorities: dict[PreparedDisplayUnitKey, int] = {}
        self._protected_prepared_units: set[PreparedDisplayUnitKey] = set()
        self._animation_timer = QTimer(self)
        self._animation_timer.setSingleShot(True)
        self._animation_timer.setTimerType(Qt.TimerType.PreciseTimer)
        self._animation_timer.timeout.connect(self.update)
        self._visible_animations: dict[int, AnimatedImage] = {}
        self._animation_display_slots: dict[int, AnimatedDisplaySlot] = {}
        # Optional (default off): magnified copies of every animation frame.
        self.magnifier_animation_enabled = False
        self._magnifier_animation_deadline: float | None = None
        self._magnifier_animation_jobs: dict[str, AnimatedMagnifierJob] = {}
        # image_id -> (needed MiB, limit MiB) when playback was skipped.
        self._magnifier_animation_skipped: dict[str, tuple[int, int]] = {}
        self._resize_render_timer = QTimer(self)
        self._resize_render_timer.setSingleShot(True)
        self._resize_render_timer.setInterval(120)
        self._resize_render_timer.timeout.connect(self._refresh_current_render)
        self._deferred_render_target: (
            tuple[
                DisplaySpread,
                tuple[ViewerImage, ...],
                object | None,
            ]
            | tuple[DisplaySpread, tuple[ViewerImage, ...]]
            | None
        ) = None
        self.magnifier_selecting = False
        self.magnifier_active = False
        self.magnifier_source_page: int | None = None
        self.magnifier_source_rect: QRectF | None = None
        self.magnifier_previous_view_state: dict[str, object] | None = None
        self.magnifier_request_generation = 0
        self._magnifier_source_image_id: str | None = None
        self._magnifier_source_normalized: QRectF | None = None
        self._magnifier_selection_rect: QRect | None = None
        self._magnifier_pixmap: QPixmap | None = None
        self._magnifier_key: ViewerRenderKey | None = None
        self._magnifier_artifact_cache: OrderedDict[
            ViewerRenderKey,
            QPixmap,
        ] = OrderedDict()
        self._magnifier_waiting_for_pdf = False
        self._magnifier_pdf_source_key = 0
        self._magnifier_spread_layout: tuple[tuple[QRectF, str], ...] = ()
        self._magnifier_spread_keys: dict[str, ViewerRenderKey] = {}
        self._magnifier_spread_pixmaps: dict[str, QPixmap] = {}
        self._magnifier_spread_promotions: dict[str, QSize] = {}
        self._magnifier_spread_zoom = 1.0
        self._pdf_loupe_fallbacks: dict[str, QPixmap] = {}
        self._pdf_loupe_requests: dict[str, ViewerRenderKey] = {}
        self._pdf_loupe_ready: dict[str, QPixmap] = {}
        self.mouse_gestures_enabled = True
        self.mouse_gesture_show_trail = True
        self.mouse_gesture_min_distance = 36
        self._gesture_recognizer = MouseGestureRecognizer(
            self.mouse_gesture_min_distance
        )
        self._gesture_trail: list[QPoint] = []
        self._right_button_down = False
        self._suppress_context_until_release = False
        self._canvas_context_provider = lambda: None
        self._canvas_click_allowed = lambda _position: True
        self._canvas_press_flags = lambda _position: {}
        self.canvas_pointer = ViewerCanvasPointerController(
            context_provider=lambda: self._canvas_context_provider(),
            click_allowed=lambda position: self._canvas_click_allowed(position),
            parent=self,
        )
        self.canvas_pointer.singleClickConfirmed.connect(
            self._confirm_canvas_single_click
        )
        self.canvas_pointer.doubleClickConfirmed.connect(
            self.fullscreenToggleRequested
        )

    @property
    def view_transform(self) -> ViewTransform:
        return self._view_transform

    @property
    def _pan(self) -> QPoint:
        return self._view_transform.pan_offset

    @_pan.setter
    def _pan(self, value: QPoint) -> None:
        self._view_transform.pan_offset = QPoint(value)

    def set_canvas_input_context(
        self,
        *,
        context_provider: Callable[[], object],
        click_allowed: Callable[[QPoint], bool],
        press_flags: Callable[[QPoint], dict[str, bool]] | None = None,
    ) -> None:
        self._canvas_context_provider = context_provider
        self._canvas_click_allowed = click_allowed
        self._canvas_press_flags = press_flags or (lambda _position: {})

    def cancel_pending_canvas_click(self) -> None:
        self.canvas_pointer.cancel()
        self._press_position = None
        self._drag_start = None
        self._canvas_press_side = None
        self._pending_canvas_click_side = None
        self.unsetCursor()

    def set_canvas_side_click_enabled(self, enabled: bool) -> None:
        self._canvas_side_click_enabled = bool(enabled)
        self.cancel_pending_canvas_click()

    def canvas_click_side_at(self, local_position: QPoint) -> str | None:
        if not self.rect().contains(local_position):
            return None
        x = local_position.x()
        center_x = self.rect().center().x()
        if x == center_x:
            return None

        layout = self._layout_for_current_images()
        if len(layout.rects) == 2:
            left_rect, right_rect = sorted(layout.rects, key=lambda rect: rect.x())
            gap_start = left_rect.right() + 1
            gap_end = right_rect.left() - 1
            if gap_start <= gap_end and gap_start <= x <= gap_end:
                return None
        return "left" if x < center_x else "right"

    def _confirm_canvas_single_click(self) -> None:
        side = self.canvas_click_side_at(
            self.mapFromGlobal(self._pending_canvas_click_global)
        )
        if side is None or side != self._pending_canvas_click_side:
            self._pending_canvas_click_side = None
            return
        self._pending_canvas_click_side = None
        self._emit_canvas_side_click(side)

    def _emit_canvas_side_click(self, side: str) -> None:
        if side == "left":
            self.leftSideClicked.emit()
        else:
            self.rightSideClicked.emit()
        self.imageLeftClicked.emit()

    def set_background_color(self, color: str) -> None:
        self.background_color = QColor(color)
        self.update()

    def set_gap(self, gap: int) -> None:
        normalized = max(0, int(gap))
        if normalized != self.gap:
            self.cancel_magnifier()
        self.gap = normalized
        self._refresh_current_render()

    def set_join_spread_pages(self, enabled: bool) -> None:
        normalized = bool(enabled)
        if normalized != self.join_spread_pages:
            self.cancel_magnifier()
        self.join_spread_pages = normalized
        self._refresh_current_render()

    def set_smooth_scaling(self, enabled: bool) -> None:
        """Compatibility adapter for profiles predating split algorithms."""

        normalized = bool(enabled)
        changed = normalized != self.smooth_scaling
        self.smooth_scaling = normalized
        if changed and self.resampling_mode == "standard":
            self.set_resampling_algorithms(
                normal_downscale=("auto" if normalized else "fast"),
                normal_upscale=("auto" if normalized else "nearest"),
            )
            return
        self.update()

    def set_render_cache_byte_limit_mib(self, memory_mib: int) -> None:
        self.set_render_cache_byte_limit_bytes(
            max(
                64,
                min(32768, int(memory_mib)),
            )
            * 1024
            * 1024
        )

    def set_render_cache_byte_limit_bytes(
        self,
        memory_bytes: int,
    ) -> None:
        self._render_cache_byte_limit = max(1, int(memory_bytes))
        self._enforce_render_cache_limit()

    def render_cache_bytes(self) -> int:
        return sum(
            pixmap.width() * pixmap.height() * 4
            for pixmap in self._render_cache.values()
        )

    def set_resampling_modes(
        self,
        *,
        normal: str | None = None,
        magnifier: str | None = None,
    ) -> None:
        """Compatibility adapter from the retired combined-mode API."""

        normal_changed = False
        magnifier_changed = False
        if normal is not None:
            normalized = normalize_resampling_mode(normal)
            if normalized != self.resampling_mode:
                self.resampling_mode = normalized
                normal_changed = True
            policy = resampling_policy_for_legacy_mode(normalized)
            self.viewer_downscale_algorithm = policy.downscale_algorithm
            self.viewer_upscale_algorithm = policy.upscale_algorithm
        if magnifier is not None:
            normalized = normalize_resampling_mode(magnifier)
            if normalized != self.magnifier_resampling_mode:
                self.magnifier_resampling_mode = normalized
                magnifier_changed = True
                if self.magnifier_selecting or self.magnifier_active:
                    self.cancel_magnifier()
            policy = resampling_policy_for_legacy_mode(normalized)
            self.magnifier_downscale_algorithm = policy.downscale_algorithm
            self.magnifier_upscale_algorithm = policy.upscale_algorithm
        self._use_explicit_resampling_policy = False
        if normal_changed:
            self._refresh_current_render()
        elif magnifier_changed:
            self.update()

    def set_resampling_algorithms(
        self,
        *,
        normal_downscale: str | None = None,
        normal_upscale: str | None = None,
        magnifier_downscale: str | None = None,
        magnifier_upscale: str | None = None,
    ) -> None:
        """Set the sole production resampling authority by scale direction."""

        normal_changed = False
        magnifier_changed = False
        if normal_downscale is not None:
            normalized = normalize_downscale_algorithm(normal_downscale)
            normal_changed |= normalized != self.viewer_downscale_algorithm
            self.viewer_downscale_algorithm = normalized
        if normal_upscale is not None:
            normalized = normalize_upscale_algorithm(normal_upscale)
            normal_changed |= normalized != self.viewer_upscale_algorithm
            self.viewer_upscale_algorithm = normalized
        if magnifier_downscale is not None:
            normalized = normalize_downscale_algorithm(magnifier_downscale)
            magnifier_changed |= normalized != self.magnifier_downscale_algorithm
            self.magnifier_downscale_algorithm = normalized
        if magnifier_upscale is not None:
            normalized = normalize_upscale_algorithm(magnifier_upscale)
            magnifier_changed |= normalized != self.magnifier_upscale_algorithm
            self.magnifier_upscale_algorithm = normalized
        self._use_explicit_resampling_policy = True
        rerender_magnifier = bool(
            magnifier_changed
            and (self.magnifier_selecting or self.magnifier_active)
        )
        if normal_changed:
            self._refresh_current_render()
        if rerender_magnifier:
            # Preserve the selected source rectangle and the last complete
            # lens frame while a new algorithm-specific result is built.  The
            # request generation rejects the old callback atomically.
            self._request_magnifier_render()
        elif magnifier_changed:
            self.update()

    def event(self, event) -> bool:  # type: ignore[override]
        handled = super().event(event)
        if (
            event.type() == QEvent.Type.DevicePixelRatioChange
            and hasattr(self, "_render_pool")
        ):
            # A monitor transition can change physical target dimensions
            # without a logical QWidget resize.
            if self._direct_display_mode:
                # The compatible raster path owns decoder sizing.  Ask the
                # window to invalidate its physical-pixel artifact instead of
                # merely repainting the old-DPR QPixmap.
                self.viewportChanged.emit()
            else:
                self._refresh_current_render()
            if self._pdf_loupe_fallbacks:
                self._request_pdf_loupe_artifacts()
        return handled

    def set_horizontal_alignment(self, alignment: str) -> None:
        if alignment not in {"left", "center", "right"}:
            alignment = "center"
        if alignment != self.horizontal_alignment:
            self.cancel_magnifier()
        self.horizontal_alignment = alignment
        self._refresh_current_render()

    def set_magnifier_enabled(self, enabled: bool) -> None:
        # Kept as a compatibility shim for older settings callers. Magnification
        # is now an immediate pointer action and no longer has a pre-enable mode.
        if not enabled:
            self.cancel_magnifier()

    def set_magnifier_options(
        self, *, zoom: float | None = None, size: int | None = None,
        allow_outside_image: bool | None = None,
    ) -> None:
        rerender = False
        zoom_changed = False
        if (
            allow_outside_image is not None
            and allow_outside_image != self.magnifier_allow_outside_image
        ):
            self.magnifier_allow_outside_image = allow_outside_image
            rerender = self.magnifier_selecting or self.magnifier_active
        if zoom is not None:
            normalized_zoom = min(4.0, max(1.5, float(zoom)))
            if not math.isclose(normalized_zoom, self.magnifier_zoom):
                self.magnifier_zoom = normalized_zoom
                zoom_changed = True
                rerender = self.magnifier_selecting or self.magnifier_active
        if size is not None:
            self.magnifier_size = min(600, max(80, int(size)))
        if rerender:
            if self._magnifier_spread_layout and zoom_changed:
                dpr = max(1.0, self.devicePixelRatioF())
                area = sum(r.width() * r.height() for r, _ in self._magnifier_spread_layout)
                self._magnifier_spread_zoom = min(
                    self.magnifier_zoom,
                    (_MAX_MAGNIFIER_ARTIFACT_PIXELS / max(1.0, area * dpr * dpr)) ** 0.5,
                )
                self._magnifier_spread_keys.clear()
                self._magnifier_spread_pixmaps.clear()
                self.magnifier_selecting = True
                self.magnifier_active = False
            position = self._mouse_pos
            if position is None and self._magnifier_selection_rect is not None:
                position = self._magnifier_selection_rect.center()
            if position is not None:
                self._update_magnifier_selection(position)
            self._request_magnifier_render()
        self.update()

    def set_magnifier_animation_enabled(self, enabled: bool) -> None:
        enabled = bool(enabled)
        if enabled == self.magnifier_animation_enabled:
            return
        self.magnifier_animation_enabled = enabled
        if not enabled:
            self._cancel_magnifier_animations()
        else:
            self.refresh_magnifier_animation()
        self.update()

    def refresh_magnifier_animation(self) -> None:
        if not self.magnifier_animation_enabled:
            return
        for image in self._images:
            key = self._magnifier_spread_keys.get(image.image_id)
            if key is None and image.image_id == self._magnifier_source_image_id:
                key = self._magnifier_key
            if key is not None and image.qimage is not None:
                self._ensure_magnifier_animation(image, key)
        self.update()

    def _cancel_magnifier_animations(self) -> None:
        for job in self._magnifier_animation_jobs.values():
            job.cancel()
        self._magnifier_animation_jobs.clear()
        self._magnifier_animation_skipped.clear()

    def _ensure_magnifier_animation(
        self,
        image: ViewerImage,
        key: ViewerRenderKey,
    ) -> None:
        animation = image.animation if image.error is None else None
        current = self._magnifier_animation_jobs.get(image.image_id)
        needed = (
            magnified_frames_bytes(key, animation)
            if self.magnifier_animation_enabled and animation is not None
            else 0
        )
        if (
            current is not None
            and current.key == key
            and current.animation is animation
            and 0 < needed <= animated_magnifier.MEMORY_LIMIT_BYTES
        ):
            return
        if current is not None:
            current.cancel()
            self._magnifier_animation_jobs.pop(image.image_id, None)
        if not needed or animation is None:
            self._magnifier_animation_skipped.pop(image.image_id, None)
            return
        if needed > animated_magnifier.MEMORY_LIMIT_BYTES:
            # Over the limit the magnifier keeps the static first frame and
            # says so, so a stopped animation is not mistaken for a bug.
            mib = 1024 * 1024
            notice = (
                -(-needed // mib),
                animated_magnifier.MEMORY_LIMIT_BYTES // mib,
            )
            if self._magnifier_animation_skipped.get(image.image_id) != notice:
                fits_frame_memory_limit(key, animation)
                self._magnifier_animation_skipped[image.image_id] = notice
            return
        self._magnifier_animation_skipped.pop(image.image_id, None)
        job = AnimatedMagnifierJob(animation, key)
        self._magnifier_animation_jobs[image.image_id] = job
        job.start()
        if not self._animation_timer.isActive():
            self._animation_timer.start(50)

    def _magnifier_animation_frame(
        self,
        image_id: str | None,
        key: ViewerRenderKey | None,
        now: float,
    ) -> tuple[QImage | None, float | None]:
        """Current magnified frame and the next repaint time, if animating."""
        job = self._magnifier_animation_jobs.get(image_id) if image_id else None
        if job is None or key is None or job.key != key:
            return None, None
        if not job.finished:
            return None, now + 0.05
        frame = job.frame_at(now)
        if frame is None:
            return None, None
        return frame, job.animation.next_change(now)

    def cancel_magnifier(self) -> bool:
        self._cancel_magnifier_animations()
        self._pdf_loupe_fallbacks.clear()
        self._pdf_loupe_requests.clear()
        self._pdf_loupe_ready.clear()
        self._magnifier_spread_layout = ()
        self._magnifier_spread_keys.clear()
        self._magnifier_spread_pixmaps.clear()
        self._magnifier_spread_promotions.clear()
        was_active = (
            self.magnifier_selecting
            or self.magnifier_active
            or self._magnifier_key is not None
            or self._magnifier_waiting_for_pdf
        )
        for task in tuple(self._render_tasks):
            if (
                task.key.purpose == "magnifier"
                and self._try_take_render_task(task)
            ):
                self._discard_render_task(task)
        self.magnifier_selecting = False
        self.magnifier_active = False
        self.magnifier_source_page = None
        self.magnifier_source_rect = None
        self.magnifier_previous_view_state = None
        self._magnifier_source_image_id = None
        self._magnifier_source_normalized = None
        self._magnifier_selection_rect = None
        self._magnifier_pixmap = None
        self._magnifier_key = None
        self._magnifier_waiting_for_pdf = False
        self._magnifier_pdf_source_key = 0
        self.magnifier_request_generation += 1
        if was_active:
            self.magnifierCancelled.emit()
            self.update()
        return was_active

    def toggle_magnifier(self, position: QPoint | None = None) -> bool:
        if (
            self.magnifier_selecting
            or self.magnifier_active
            or self._magnifier_key is not None
            or self._magnifier_waiting_for_pdf
        ):
            self.cancel_magnifier()
            return True
        target = QPoint(position) if position is not None else self._mouse_pos
        if target is None or not self._begin_magnifier_selection(target):
            return False
        self._request_magnifier_render()
        return True

    def set_auto_hide_cursor(self, enabled: bool) -> None:
        # FullscreenChromeController owns cursor idling. Keep this method only
        # as a source-compatible normal-cursor reset for older integrations.
        del enabled
        self.unsetCursor()

    def set_mouse_gesture_options(
        self,
        *,
        enabled: bool | None = None,
        show_trail: bool | None = None,
        min_distance: int | None = None,
    ) -> None:
        previous_policy = (self.mouse_gestures_enabled, self.mouse_gesture_min_distance)
        if enabled is not None:
            self.mouse_gestures_enabled = bool(enabled)
        if show_trail is not None:
            self.mouse_gesture_show_trail = bool(show_trail)
        if min_distance is not None:
            self.mouse_gesture_min_distance = max(12, min(200, int(min_distance)))
        if previous_policy != (self.mouse_gestures_enabled, self.mouse_gesture_min_distance):
            if self._gesture_recognizer.active:
                self.cancel_mouse_gesture()
            self._gesture_recognizer = MouseGestureRecognizer(self.mouse_gesture_min_distance)
        if not self.mouse_gesture_show_trail:
            self._gesture_trail.clear()
            self.update()

    @property
    def gesture_in_progress(self) -> bool:
        return self._right_button_down and bool(self._gesture_recognizer.pattern)

    @property
    def displayed_page_indexes(self) -> tuple[int, ...]:
        return tuple(slot.page_index for slot in self._spread.slots)

    def displayed_page_at(self, position: QPoint) -> int | None:
        """Hit-test the last painted layout, including RTL, zoom and rotation."""
        for rect, image, pixmap in reversed(self._last_image_layout):
            if rect.contains(position) and not pixmap.isNull():
                return image.page_index
        return None

    def displayed_source_snapshot(
        self,
        page_index: int,
    ) -> tuple[QImage | None, tuple[int, int] | None, str | None] | None:
        """Return source metadata from the atomically committed frame.

        Runtime-backed books intentionally do not mirror decoded sources into
        ``ImageCache``.  Clipboard/page-info actions therefore project from
        the same committed frame as paint instead of consulting requested-page
        state or a second cache owner.
        """

        for image in self._images:
            if image.page_index != int(page_index):
                continue
            source = (
                QImage(image.qimage)
                if image.qimage is not None and not image.qimage.isNull()
                else (
                    image.pixmap.toImage()
                    if image.pixmap is not None and not image.pixmap.isNull()
                    else None
                )
            )
            return source, image.original_size, image.error
        return None

    @property
    def gesture_trail(self) -> tuple[QPoint, ...]:
        return tuple(self._gesture_trail)

    def cancel_mouse_gesture(self) -> bool:
        was_active = (
            self._right_button_down
            or self._gesture_recognizer.active
            or bool(self._gesture_trail)
        )
        self._gesture_recognizer.cancel()
        self._gesture_trail.clear()
        if self._right_button_down:
            self._suppress_context_until_release = True
        self.update()
        return was_active

    def set_rotation_angle(self, angle: int) -> None:
        normalized = angle % 360
        if normalized != self.rotation_angle:
            self.cancel_magnifier()
        self.rotation_angle = normalized
        self._pan = QPoint(0, 0)
        self._view_transform.rotation = normalized
        self._view_transform.generation += 1
        self._refresh_current_render()

    def set_fit_mode(self, fit_mode: str) -> None:
        if fit_mode != self.fit_mode:
            self.cancel_magnifier()
        self.fit_mode = fit_mode
        if fit_mode in {"fit_window", "fit_no_upscale", "fit_width", "fit_height"}:
            self._pan = QPoint(0, 0)
            self._view_transform.generation += 1
        self._refresh_current_render()

    def set_manual_zoom(
        self,
        zoom: float,
        *,
        anchor: QPoint | None = None,
    ) -> None:
        self.cancel_magnifier()
        normalized = min(8.0, max(0.05, zoom))
        anchor_point = QPoint(
            anchor if anchor is not None else self.rect().center()
        )
        old_layout = self._layout_for_current_images()
        old_bounds = self._layout_bounds(old_layout)
        if old_bounds.isEmpty():
            relative_x = relative_y = 0.5
        else:
            relative_x = min(
                1.0,
                max(
                    0.0,
                    (anchor_point.x() - old_bounds.left())
                    / max(1, old_bounds.width()),
                ),
            )
            relative_y = min(
                1.0,
                max(
                    0.0,
                    (anchor_point.y() - old_bounds.top())
                    / max(1, old_bounds.height()),
                ),
            )

        self.manual_zoom = normalized
        self.fit_mode = "manual_zoom"
        self._pan = QPoint(0, 0)
        base_layout = self._layout_for_current_images()
        base_bounds = self._layout_bounds(base_layout)
        anchored_pan = QPoint(
            round(
                anchor_point.x()
                - (base_bounds.left() + relative_x * base_bounds.width())
            ),
            round(
                anchor_point.y()
                - (base_bounds.top() + relative_y * base_bounds.height())
            ),
        )
        self._set_pan(anchored_pan)
        self._view_transform.zoom_factor = normalized
        self._view_transform.zoom_anchor = QPointF(anchor_point)
        self._view_transform.generation += 1
        self.zoomChanged.emit(self.manual_zoom)
        self._refresh_current_render()

    def reset_zoom(self) -> None:
        self.cancel_magnifier()
        self.fit_mode = "fit_window"
        self.manual_zoom = 1.0
        self._pan = QPoint(0, 0)
        self._view_transform.zoom_factor = 1.0
        self._view_transform.zoom_anchor = None
        self._view_transform.generation += 1
        self._refresh_current_render()

    def scroll_forward(self) -> bool:
        return self._scroll_vertical(1)

    def scroll_backward(self) -> bool:
        return self._scroll_vertical(-1)

    def set_pages(
        self,
        spread: DisplaySpread,
        pages: list[ViewerImage],
        *,
        frame_token: object | None = None,
    ) -> None:
        if self._direct_display_mode:
            return
        same_display_unit = (
            spread.start_index == self._spread.start_index
            and tuple(slot.page_index for slot in spread.slots)
            == tuple(slot.page_index for slot in self._spread.slots)
        )
        if not same_display_unit:
            self.cancel_magnifier()
            self._pan = QPoint(0, 0)
            self._view_transform.zoom_anchor = None
            self._view_transform.generation += 1
        self._prepare_display(spread, pages, frame_token=frame_token)

    def set_direct_display_mode(self, active: bool) -> None:
        """Enable the QPixmap-only display-ready commit boundary.

        Entering the mode invalidates every production resize/render/prepared
        request, but snapshots the last complete pixmap first so switching
        pipelines cannot blank an already painted frame.
        """

        normalized = bool(active)
        if normalized == self._direct_display_mode:
            return
        if normalized:
            layout = self._layout_for_current_images()
            preserved_images: list[ViewerImage] = []
            for image, rect in zip(self._images, layout.rects):
                pixmap = self._pixmap_for_paint(image, rect)
                preserved_images.append(
                    replace(
                        image,
                        pixmap=(
                            QPixmap(pixmap)
                            if pixmap is not None and not pixmap.isNull()
                            else None
                        ),
                        qimage=None,
                        pre_rotated=True,
                        display_prepared=(
                            pixmap is not None and not pixmap.isNull()
                        ),
                    )
                )
            self.cancel_magnifier()
            self._resize_render_timer.stop()
            self._deferred_render_target = None
            self._invalidate_render_requests(clear_cache=True)
            self._images = preserved_images
            self._direct_current_frame_serial = 0
            self._direct_current_frame_token = None
        else:
            self._direct_current_frame_serial = 0
            self._direct_current_frame_token = None
        self._content_paint_ack_pending = False
        self._direct_display_mode = normalized

    def commit_display_ready_single(
        self,
        spread: DisplaySpread,
        page_index: int,
        image_id: str,
        original_size: tuple[int, int],
        pixmap: QPixmap,
        frame_token: object,
    ) -> int:
        """Atomically publish one already prepared QPixmap-only frame."""

        if (
            not spread.is_single
            or len(spread.slots) != 1
            or spread.slots[0].page_index != int(page_index)
            or spread.slots[0].image_id != str(image_id)
        ):
            raise ValueError("direct display commit requires one matching page")
        width, height = (int(original_size[0]), int(original_size[1]))
        if width <= 0 or height <= 0:
            raise ValueError("original_size must contain positive dimensions")
        if pixmap.isNull():
            raise ValueError("direct display pixmap must not be null")

        return self.commit_display_ready_frame(
            spread,
            (
                ViewerImage(
                    page_index=int(page_index),
                    image_id=str(image_id),
                    pixmap=QPixmap(pixmap),
                    original_size=(width, height),
                    pre_rotated=True,
                    qimage=None,
                    display_prepared=True,
                ),
            ),
            frame_token,
        )

    def commit_display_ready_frame(
        self,
        spread: DisplaySpread,
        images: Iterable[ViewerImage],
        frame_token: object,
    ) -> int:
        """Publish one complete runtime-prepared frame in a single swap.

        A book runtime may provide a single page, a normal two-page spread, or
        two split artifacts derived from one wide logical page.  Every image
        must already be terminal: it either owns a non-null display pixmap or
        carries an error placeholder.  Source ``QImage`` handles may remain
        attached for magnifier work; they are not used for the main paint.
        """

        if not self._direct_display_mode:
            raise RuntimeError("display-ready runtime mode is not active")
        prepared = tuple(images)
        if not prepared:
            raise ValueError("display-ready frame must contain an image")
        spread_pages = {slot.page_index for slot in spread.slots}
        prepared_pages = {image.page_index for image in prepared}
        if prepared_pages != spread_pages:
            raise ValueError("display-ready frame does not match its spread")
        if not spread.is_single and len(prepared) != len(spread.slots):
            raise ValueError("display-ready spread must contain every slot once")
        for image in prepared:
            has_pixmap = image.pixmap is not None and not image.pixmap.isNull()
            if not has_pixmap and not image.error:
                raise ValueError(
                    "display-ready image must contain a pixmap or error"
                )

        same_display_unit = (
            spread.start_index == self._spread.start_index
            and tuple(slot.page_index for slot in spread.slots)
            == tuple(slot.page_index for slot in self._spread.slots)
        )
        if not same_display_unit:
            self._pan = QPoint(0, 0)
            self._view_transform.zoom_anchor = None
            self._view_transform.generation += 1

        self._direct_frame_serial += 1
        frame_serial = self._direct_frame_serial
        committed_images = tuple(
            replace(
                image,
                pixmap=(
                    QPixmap(image.pixmap)
                    if image.pixmap is not None and not image.pixmap.isNull()
                    else None
                ),
                loading=False,
                display_prepared=(
                    image.pixmap is not None and not image.pixmap.isNull()
                ),
            )
            for image in prepared
        )
        self._direct_current_frame_serial = frame_serial
        self._direct_current_frame_token = frame_token
        self._spread = spread
        self._images = list(committed_images)
        self._content_paint_ack_pending = True
        self.update()
        self._emit_frame_committed(
            spread,
            committed_images,
            frame_token=frame_token,
        )
        self.displayCommitted.emit(
            tuple(image.image_id for image in committed_images)
        )
        return frame_serial

    def queue_pending_committed_frame_paint(self) -> bool:
        """Post a paint request for the latest committed atomic frame.

        Rapid input can outrun queued paint events. Request the latest frame
        without synchronously painting or changing decode ownership.
        """

        if (
            not self._direct_display_mode
            or not self._content_paint_ack_pending
            or not self._images
            or not self.isVisible()
        ):
            return False
        self.update()
        return True

    @staticmethod
    def from_qimage(
        page_index: int,
        image_id: str,
        qimage: QImage,
        original_size: tuple[int, int],
        rendered_size: tuple[int, int] | None = None,
        pre_rotated: bool = False,
        create_pixmap: bool = True,
        source_generation: int = 0,
        source_identity: str = "",
        split_range: tuple[int, int, int, int] | None = None,
        source_is_preview: bool = False,
    ) -> ViewerImage:
        return ViewerImage(
            page_index=page_index,
            image_id=image_id,
            pixmap=QPixmap.fromImage(qimage) if create_pixmap else None,
            original_size=original_size,
            rendered_size=rendered_size,
            pre_rotated=pre_rotated,
            qimage=QImage(qimage),
            source_generation=int(source_generation),
            source_identity=str(source_identity),
            split_range=split_range,
            source_is_preview=bool(source_is_preview),
        )

    @staticmethod
    def loading_page(page_index: int, image_id: str) -> ViewerImage:
        return ViewerImage(page_index=page_index, image_id=image_id, pixmap=None, original_size=None, loading=True)

    @staticmethod
    def error_page(page_index: int, image_id: str, error: str) -> ViewerImage:
        return ViewerImage(page_index=page_index, image_id=image_id, pixmap=None, original_size=None, error=error)

    def clear(self) -> None:
        self._animation_timer.stop()
        self._visible_animations.clear()
        self.cancel_magnifier()
        self._invalidate_render_requests(clear_cache=True)
        self._direct_current_frame_serial = 0
        self._direct_current_frame_token = None
        self._content_paint_ack_pending = False
        self._spread = DisplaySpread(0, tuple(), True)
        self._images = []
        self._last_draw_layout.clear()
        self._last_image_layout.clear()
        self._pan = QPoint(0, 0)
        self.update()

    @property
    def presentation_surface(self) -> PresentationSurface:
        return self._presentation_surface

    def apply_presentation_surface(
        self,
        surface: PresentationSurface,
    ) -> bool:
        """Project the presentation owner's fenced canvas disposition.

        Image readiness is deliberately not used to infer this state.  An
        older open/resize callback therefore cannot turn a committed frame
        back into the idle prompt, even when it arrives after the first paint.
        """

        if not isinstance(surface, PresentationSurface):
            raise TypeError("surface must be PresentationSurface")
        current = self._presentation_surface
        if surface.revision < current.revision:
            return False
        if surface.revision == current.revision and surface != current:
            return False
        if surface == current:
            return True
        self._presentation_surface = surface
        if surface.mode in {
            PresentationSurfaceMode.EMPTY,
            PresentationSurfaceMode.ERROR,
        }:
            self.clear()
        else:
            self.update()
        return True

    def current_resolution_text(self) -> str:
        if not self._images:
            return ""
        parts = []
        for image in self._images:
            size = image.rendered_size or image.original_size
            if size is not None:
                parts.append(f"{size[0]}x{size[1]}")
            elif image.error:
                parts.append("error")
            else:
                parts.append("loading")
        return " + ".join(parts)

    def show_filter_notice(self, message: str, duration_ms: int) -> None:
        self._filter_notice_text = message
        self._filter_notice_timer.start(duration_ms)
        self.update()

    def _clear_filter_notice(self) -> None:
        self._filter_notice_text = ""
        self.update()

    def _draw_filter_notice(self, painter: QPainter) -> None:
        if not self._filter_notice_text:
            return
        metrics = painter.fontMetrics()
        text = metrics.elidedText(self._filter_notice_text, Qt.TextElideMode.ElideRight, max(30, self.width() - 48))
        rect = QRect(12, 12, metrics.horizontalAdvance(text) + 20, metrics.height() + 12)
        painter.save()
        painter.fillRect(rect, QColor(24, 24, 24, 210))
        painter.setPen(Qt.GlobalColor.white)
        painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, text)
        painter.restore()

    def paintEvent(self, event) -> None:  # type: ignore[override]
        painter = QPainter(self)
        projection = self.image_filter_projection
        projection.begin_paint(magnifier=self.magnifier_active)
        painter.fillRect(self.rect(), self.background_color)
        # Runtime-prepared frames already own their exact resampling algorithm.
        # This hint is only a safety net for subpixel DPR rounding and legacy
        # artifacts; it is no longer a user-visible second quality authority.
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)

        if not self._images:
            self._animation_timer.stop()
            self._visible_animations.clear()
            self._retain_animation_display_slots(set())
            painter.setPen(QColor("#777777"))
            surface = self._presentation_surface
            if surface.mode is PresentationSurfaceMode.EMPTY:
                message = tr('画像を開いてください')
            elif surface.mode is PresentationSurfaceMode.ERROR:
                message = surface.message or tr('画像を開けませんでした')
            else:
                message = surface.message or tr('読み込み中…')
            painter.drawText(
                self.rect(),
                Qt.AlignmentFlag.AlignCenter,
                message,
            )
            self._draw_gesture_trail(painter)
            self._draw_filter_notice(painter)
            projection.finish_paint()
            return

        layout = self._layout_for_current_images()
        self._sync_view_transform(layout)
        self._last_draw_layout = []
        self._last_image_layout = []
        painted_image_ids: list[str] = []
        now = monotonic()
        visible_animations: dict[int, AnimatedImage] = {}
        animation_deadline: float | None = None
        animated_slots: set[int] = set()
        for slot, (image, rect) in enumerate(zip(self._images, layout.rects)):
            animation = image.animation if image.error is None else None
            if animation is not None:
                if id(animation) not in self._visible_animations:
                    # ZipPla restarts an animation when its page appears.
                    animation.start(now)
                visible_animations[id(animation)] = animation
                animated_slots.add(slot)
                drawn, exact = self._draw_animation_frame(
                    painter, image, animation, rect, now, slot,
                )
                if drawn:
                    deadline = (
                        animation.next_change(now)
                        if exact
                        else now + _ANIMATION_DECODE_POLL_SECONDS
                    )
                    animation_deadline = (
                        deadline
                        if animation_deadline is None
                        else min(animation_deadline, deadline)
                    )
                    fallback = image.pixmap
                    if fallback is not None:
                        self._last_draw_layout.append((rect, fallback))
                        self._last_image_layout.append((rect, image, fallback))
                    painted_image_ids.append(image.image_id)
                    continue
                # No decoded frame yet: paint the prepared first frame below.
                deadline = (
                    animation.next_change(now)
                    if exact
                    else now + _ANIMATION_DECODE_POLL_SECONDS
                )
                animation_deadline = (
                    deadline
                    if animation_deadline is None
                    else min(animation_deadline, deadline)
                )
            pixmap = self._pixmap_for_paint(image, rect)
            if pixmap is not None:
                corrected = projection.select(("page", slot, image.image_id), pixmap)
                natural_size = pixmap.deviceIndependentSize()
                exact_runtime_artifact = (
                    self._direct_display_mode
                    and image.display_prepared
                    and abs(natural_size.width() - rect.width()) <= 0.51
                    and abs(natural_size.height() - rect.height()) <= 0.51
                )
                if corrected is not None:
                    if exact_runtime_artifact and corrected.size() == pixmap.size():
                        painter.drawImage(rect.topLeft(), corrected)
                    else:
                        painter.drawImage(rect, corrected)
                elif exact_runtime_artifact:
                    # The book runtime already produced exact physical pixels
                    # and attached the matching DPR.  Point-form drawing keeps
                    # that artifact at its natural device-independent size,
                    # avoiding a hidden second resize in QPainter.
                    painter.drawPixmap(rect.topLeft(), pixmap)
                else:
                    painter.drawPixmap(rect, pixmap)
                self._last_draw_layout.append((rect, pixmap))
                self._last_image_layout.append((rect, image, pixmap))
                painted_image_ids.append(image.image_id)
            else:
                self._draw_placeholder(painter, rect, image)
                if image.error:
                    # A terminal error placeholder is still a completed frame.
                    # Report it so after-paint scheduling and Browser gating
                    # cannot wait forever for a pixmap that will never exist.
                    painted_image_ids.append(image.image_id)
        self._visible_animations = visible_animations
        if self._animation_display_slots:
            self._retain_animation_display_slots(animated_slots)
        self._magnifier_animation_deadline = None
        self._draw_magnifier(painter, now)
        projection.finish_paint()
        if self._magnifier_animation_deadline is not None:
            animation_deadline = (
                self._magnifier_animation_deadline
                if animation_deadline is None
                else min(animation_deadline, self._magnifier_animation_deadline)
            )
        if animation_deadline is None:
            self._animation_timer.stop()
        else:
            delay = max(_ANIMATION_MIN_REPAINT_SECONDS, animation_deadline - now)
            self._animation_timer.start(max(1, round(delay * 1000)))
        self._draw_gesture_trail(painter)
        self._draw_filter_notice(painter)
        if painted_image_ids and self._content_paint_ack_pending:
            painted_ids = tuple(painted_image_ids)
            self._content_paint_ack_pending = False
            self.contentPainted.emit(painted_ids)
            if (
                self._direct_display_mode
                and self._direct_current_frame_serial > 0
            ):
                self.framePainted.emit(
                    self._direct_current_frame_serial,
                    painted_ids,
                )

    def _draw_animation_frame(
        self,
        painter: QPainter,
        image: ViewerImage,
        animation: AnimatedImage,
        rect: QRect,
        now: float,
        slot: int,
    ) -> tuple[bool, bool]:
        """Draw a prepared frame, or let the caller paint the poster."""
        key = self._render_key_for_source(
            image, rect, id(animation), max_pixels=DISPLAY_FRAME_CACHE_BYTES // 4,
        )
        display = self._animation_display_slots.get(slot)
        if display is None:
            display = AnimatedDisplaySlot()
            self._animation_display_slots[slot] = display
        frame, exact = display.frame_for_paint(animation, key, now)
        if frame is None:
            return False, exact
        corrected = self.image_filter_projection.select(
            ("animation", slot, key), frame, animated=True,
        )
        if corrected is not None:
            frame = corrected
        natural = frame.deviceIndependentSize()
        if abs(natural.width() - rect.width()) <= 0.51 and abs(natural.height() - rect.height()) <= 0.51:
            painter.drawImage(rect.topLeft(), frame)
        else:
            # The same safety fallback as the static viewer for a bounded
            # monolithic artifact at extreme zoom.
            painter.drawImage(rect, frame)
        return True, exact

    def _retain_animation_display_slots(self, visible: set[int]) -> None:
        for slot in self._animation_display_slots.keys() - visible:
            self._animation_display_slots.pop(slot).clear()

    def resizeEvent(self, event: QResizeEvent) -> None:  # type: ignore[override]
        if event.size() != event.oldSize():
            if self.magnifier_selecting or self.magnifier_active:
                self.cancel_magnifier()
            if not self._direct_display_mode:
                pending = self._pending_display
                if pending is not None:
                    if pending.frame_token is not None:
                        # A page request belongs to the old viewport/DPR
                        # identity. Keep the last committed frame; Window will
                        # issue a new presentation token for the resized view.
                        deferred_render_target = (
                            self._spread,
                            tuple(self._images),
                            None,
                        )
                    else:
                        deferred_render_target = (
                            pending.spread,
                            pending.images,
                            None,
                        )
                elif self._deferred_render_target is not None:
                    deferred_render_target = self._deferred_render_target
                else:
                    deferred_render_target = (
                        self._spread,
                        tuple(self._images),
                        None,
                    )
                # Reject old-size work immediately, but retain the last complete
                # frame until the debounced replacement is ready.
                self._invalidate_render_requests(clear_cache=False)
                self._deferred_render_target = deferred_render_target
                self._resize_render_timer.start()
        if self.fit_mode in {"fit_window", "fit_no_upscale", "fit_width", "fit_height"}:
            self._pan = QPoint(0, 0)
        elif self.fit_mode == "manual_zoom":
            self._set_pan(self._pan)
        super().resizeEvent(event)
        self.viewportChanged.emit()

    def wheelEvent(self, event: QWheelEvent) -> None:  # type: ignore[override]
        delta = event.angleDelta().y()
        sequence_finished = event.isEndEvent()
        if delta == 0:
            if sequence_finished:
                self.wheelSequenceFinished.emit()
                event.accept()
                return
            event.ignore()
            return

        if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            factor = 1.15 if delta > 0 else 1 / 1.15
            base = self._scale_for_current_mode() if self.fit_mode != "manual_zoom" else self.manual_zoom
            self.set_manual_zoom(
                base * factor,
                anchor=event.position().toPoint(),
            )
            if sequence_finished:
                self.wheelSequenceFinished.emit()
            event.accept()
            return

        if delta < 0:
            self.wheelInputObserved.emit(int(event.timestamp()))
            self.nextRequested.emit()
        else:
            self.wheelInputObserved.emit(int(event.timestamp()))
            self.previousRequested.emit()
        if sequence_finished:
            self.wheelSequenceFinished.emit()
        event.accept()

    def mousePressEvent(self, event: QMouseEvent) -> None:  # type: ignore[override]
        self._show_cursor_temporarily()
        if event.button() == Qt.MouseButton.MiddleButton:
            if self.toggle_magnifier(event.position().toPoint()):
                event.accept()
                return
        if event.button() == Qt.MouseButton.BackButton:
            self.extraMouseButtonPressed.emit("back")
            event.accept()
            return
        if event.button() == Qt.MouseButton.ForwardButton:
            self.extraMouseButtonPressed.emit("forward")
            event.accept()
            return
        if event.button() == Qt.MouseButton.RightButton:
            self.cancel_pending_canvas_click()
            self._right_button_down = True
            self._suppress_context_until_release = False
            if self.mouse_gestures_enabled:
                self._gesture_trail = [event.position().toPoint()]
                point = event.position()
                self._gesture_recognizer.begin((point.x(), point.y()))
            else:
                self._gesture_trail.clear()
            event.accept()
            return
        if event.button() == Qt.MouseButton.LeftButton:
            position = event.position().toPoint()
            global_position = event.globalPosition().toPoint()
            flags = self._canvas_press_flags(global_position)
            self._press_position = position
            self._drag_start = position
            self._drag_origin = QPoint(self._pan)
            allowed = self.canvas_pointer.begin(
                local_position=position,
                global_position=global_position,
                button=event.button(),
                modifiers=event.modifiers(),
                fullscreen=bool(flags.get("fullscreen", False)),
                overlay=bool(flags.get("overlay", False)),
                edge_trigger=bool(flags.get("edge_trigger", False)),
                mouse_gesture=bool(flags.get("mouse_gesture", False)),
                drop_active=bool(flags.get("drop_active", False)),
            )
            self._canvas_press_side = (
                self.canvas_click_side_at(position) if allowed else None
            )
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # type: ignore[override]
        self._show_cursor_temporarily()
        self._mouse_pos = event.position().toPoint()
        if (
            (self.magnifier_selecting or self.magnifier_active)
            and not (
                event.buttons()
                & (
                    Qt.MouseButton.LeftButton
                    | Qt.MouseButton.RightButton
                )
            )
        ):
            self._update_magnifier_selection(self._mouse_pos)
            event.accept()
            return
        if self._right_button_down:
            point = event.position()
            if self._gesture_recognizer.active:
                self._gesture_trail.append(point.toPoint())
                self._gesture_recognizer.update((point.x(), point.y()))
            if self.mouse_gesture_show_trail:
                self.update()
            event.accept()
            return
        if (
            self._drag_start is not None
            and event.buttons() & Qt.MouseButton.LeftButton
        ):
            state = self.canvas_pointer.move(event.position().toPoint())
            delta = event.position().toPoint() - self._drag_start
            if state is ViewerCanvasPointerState.PANNING:
                self.setCursor(Qt.CursorShape.ClosedHandCursor)
                if self._can_pan():
                    if self._set_pan(self._drag_origin + delta):
                        self.update()
                event.accept()
                return
        if self._can_pan():
            self.setCursor(Qt.CursorShape.OpenHandCursor)
        elif self.cursor().shape() in {
            Qt.CursorShape.OpenHandCursor,
            Qt.CursorShape.ClosedHandCursor,
        }:
            self.unsetCursor()
        super().mouseMoveEvent(event)

    def leaveEvent(self, event) -> None:  # type: ignore[override]
        self._mouse_pos = None
        super().leaveEvent(event)

    def _show_cursor_temporarily(self) -> None:
        return

    def _hide_cursor(self) -> None:
        return

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:  # type: ignore[override]
        if event.button() == Qt.MouseButton.MiddleButton and (
            self.magnifier_selecting or self.magnifier_active
        ):
            event.accept()
            return
        if event.button() in {
            Qt.MouseButton.BackButton,
            Qt.MouseButton.ForwardButton,
        }:
            event.accept()
            return
        if event.button() == Qt.MouseButton.RightButton:
            release_position = event.position().toPoint()
            suppressed = self._suppress_context_until_release
            pattern = ""
            if self._gesture_recognizer.active:
                point = event.position()
                pattern = self._gesture_recognizer.finish((point.x(), point.y()))
            self._right_button_down = False
            self._suppress_context_until_release = False
            self._gesture_trail.clear()
            self.update()
            if not suppressed:
                if pattern:
                    self.gestureRecognized.emit(pattern)
                else:
                    self.contextMenuRequested.emit(release_position)
            event.accept()
            return
        if event.button() == Qt.MouseButton.LeftButton and self._drag_start is not None:
            local_position = event.position().toPoint()
            global_position = event.globalPosition().toPoint()
            release_side = self.canvas_click_side_at(local_position)
            if (
                self._canvas_press_side is not None
                and release_side == self._canvas_press_side
            ):
                self._pending_canvas_click_side = release_side
                self._pending_canvas_click_global = QPoint(global_position)
                self.canvas_pointer.release(
                    local_position=local_position,
                    global_position=global_position,
                    immediate=self._canvas_side_click_enabled,
                )
            else:
                self.canvas_pointer.cancel()
                self._pending_canvas_click_side = None
            self._drag_start = None
            self._press_position = None
            self._canvas_press_side = None
            self.unsetCursor()
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:  # type: ignore[override]
        side = self.canvas_click_side_at(event.position().toPoint())
        if (
            self._canvas_side_click_enabled
            and side is not None
            and event.button() == Qt.MouseButton.LeftButton
            and event.modifiers() == Qt.KeyboardModifier.NoModifier
            and self._canvas_click_allowed(event.globalPosition().toPoint())
        ):
            self.canvas_pointer.cancel()
            self._drag_start = None
            self._press_position = None
            self._canvas_press_side = None
            self._pending_canvas_click_side = None
            self.unsetCursor()
            self._emit_canvas_side_click(side)
            event.accept()
            return
        if self.canvas_pointer.double_click(
            button=event.button(),
            modifiers=event.modifiers(),
            global_position=event.globalPosition().toPoint(),
        ):
            self._drag_start = None
            self._press_position = None
            self._canvas_press_side = None
            self._pending_canvas_click_side = None
            self.unsetCursor()
            event.accept()
            return
        super().mouseDoubleClickEvent(event)

    def focusOutEvent(self, event) -> None:  # type: ignore[override]
        self.cancel_pending_canvas_click()
        super().focusOutEvent(event)

    def contextMenuEvent(self, event: QContextMenuEvent) -> None:  # type: ignore[override]
        event.accept()

    @staticmethod
    def _layout_bounds(layout: SpreadLayout) -> QRect:
        if not layout.rects:
            return QRect()
        bounds = QRect(layout.rects[0])
        for rect in layout.rects[1:]:
            bounds = bounds.united(rect)
        return bounds

    def _clamped_pan(self, proposed: QPoint) -> QPoint:
        base_layout = self._layout_for_images(
            self._spread,
            self._images,
            pan=QPoint(0, 0),
        )
        bounds = self._layout_bounds(base_layout)
        x = int(proposed.x())
        y = int(proposed.y())
        if bounds.width() <= self.width():
            x = 0
        else:
            x = max(
                self.width() - (bounds.x() + bounds.width()),
                min(-bounds.x(), x),
            )
        if bounds.height() <= self.height():
            y = 0
        else:
            y = max(
                self.height() - (bounds.y() + bounds.height()),
                min(-bounds.y(), y),
            )
        return QPoint(x, y)

    def _set_pan(self, proposed: QPoint) -> bool:
        clamped = self._clamped_pan(proposed)
        if clamped == self._pan:
            return False
        self._pan = clamped
        self._view_transform.generation += 1
        return True

    def _sync_view_transform(self, layout: SpreadLayout) -> None:
        dpr = max(1.0, float(self.devicePixelRatioF()))
        self._view_transform.zoom_factor = float(self.manual_zoom)
        self._view_transform.viewport_physical_size = QSize(
            max(1, round(self.width() * dpr)),
            max(1, round(self.height() * dpr)),
        )
        self._view_transform.display_unit_physical_bounds = QSize(
            max(0, round(layout.content_size.width() * dpr)),
            max(0, round(layout.content_size.height() * dpr)),
        )
        self._view_transform.rotation = self.rotation_angle % 360
        self._view_transform.device_pixel_ratio = dpr

    def _can_pan(self) -> bool:
        content_size = self._layout_for_current_images().content_size
        return (
            self.fit_mode in {"manual_zoom", "actual_size"}
            and (
                content_size.width() > self.width()
                or content_size.height() > self.height()
            )
        )

    def can_pan_with_key(
        self,
        key: int,
        modifiers: Qt.KeyboardModifier,
    ) -> bool:
        if not self._can_pan() or modifiers not in {
            Qt.KeyboardModifier.NoModifier,
            Qt.KeyboardModifier.ShiftModifier,
        }:
            return False
        return key in {
            Qt.Key.Key_Left,
            Qt.Key.Key_Right,
            Qt.Key.Key_Up,
            Qt.Key.Key_Down,
        }

    def pan_with_key(
        self,
        key: int,
        modifiers: Qt.KeyboardModifier,
    ) -> bool:
        if not self.can_pan_with_key(key, modifiers):
            return False
        large = modifiers == Qt.KeyboardModifier.ShiftModifier
        horizontal_step = max(40, round(self.width() * (0.4 if large else 0.1)))
        vertical_step = max(40, round(self.height() * (0.4 if large else 0.1)))
        delta = {
            Qt.Key.Key_Left: QPoint(horizontal_step, 0),
            Qt.Key.Key_Right: QPoint(-horizontal_step, 0),
            Qt.Key.Key_Up: QPoint(0, vertical_step),
            Qt.Key.Key_Down: QPoint(0, -vertical_step),
        }[Qt.Key(key)]
        if not self._set_pan(self._pan + delta):
            return False
        self.update()
        return True

    def _scroll_vertical(self, direction: int) -> bool:
        if not self._images:
            return False
        content_size = self._layout_for_current_images().content_size
        overflow = content_size.height() - self.height()
        if overflow <= 4:
            return False

        min_pan = -((overflow + 1) // 2)
        max_pan = overflow // 2
        step = max(60, int(self.height() * 0.82))
        old_y = self._pan.y()
        new_y = old_y - step if direction > 0 else old_y + step
        new_y = max(min_pan, min(max_pan, new_y))
        if new_y == old_y:
            return False
        if not self._set_pan(QPoint(self._pan.x(), new_y)):
            return False
        self.update()
        return True

    def _scale_for_current_mode(self) -> float:
        return self._layout_for_current_images().scale

    def _content_size(self, scale: float) -> QSize:
        if not self._images:
            return QSize(0, 0)

        width = sum(max(1, round(self._base_size(image).width() * scale)) for image in self._images)
        if len(self._images) > 1:
            width += self._effective_gap() * (len(self._images) - 1)
        height = max(max(1, round(self._base_size(image).height() * scale)) for image in self._images)
        return QSize(width, height)

    def _layout_for_current_images(self) -> SpreadLayout:
        return self._layout_for_images(self._spread, self._images)

    def _layout_for_images(
        self,
        spread: DisplaySpread,
        images: list[ViewerImage] | tuple[ViewerImage, ...],
        *,
        pan: QPoint | None = None,
    ) -> SpreadLayout:
        sizes = [
            (self._base_size(image).width(), self._base_size(image).height())
            for image in images
        ]
        return calculate_spread_layout(
            sizes,
            (self.width(), self.height()),
            fit_mode=self.fit_mode,
            manual_zoom=self.manual_zoom,
            gap=self.gap,
            join_spread_pages=self.join_spread_pages,
            spread_is_single=spread.is_single,
            horizontal_alignment=self.horizontal_alignment,
            pan=(
                (pan if pan is not None else self._pan).x(),
                (pan if pan is not None else self._pan).y(),
            ),
        )

    def _effective_gap(self) -> int:
        if (
            self.join_spread_pages
            and len(self._images) == 2
            and not self._spread.is_single
        ):
            return 0
        return self.gap if len(self._images) > 1 else 0

    def _base_size(self, image: ViewerImage) -> QSize:
        if image.original_size is not None:
            size = QSize(*image.original_size)
        elif image.pixmap is not None:
            size = image.pixmap.size()
        else:
            size = QSize(360, 520)
        if self.rotation_angle in (90, 270):
            return QSize(size.height(), size.width())
        return size

    def _pixmap_for_paint(
        self,
        image: ViewerImage,
        target_rect: QRect,
    ) -> QPixmap | None:
        key = self._viewer_render_key(image, target_rect)
        if key is None:
            return self._display_pixmap(image)
        cached = self._render_cache.get(key)
        if cached is not None:
            self._render_cache.move_to_end(key)
            return cached
        return self._last_rendered_by_image.get(
            image.image_id,
            self._display_pixmap(image),
        )

    def _viewer_render_key(
        self,
        image: ViewerImage,
        target_rect: QRect,
    ) -> ViewerRenderKey | None:
        if (
            image.qimage is None
            or (
                self.resampling_mode != "standard"
                and target_rect.size() == self._base_size(image)
                and (self.rotation_angle == 0 or image.pre_rotated)
                and image.pixmap is not None
            )
        ):
            return None
        return self._render_key_for_source(image, target_rect, int(image.qimage.cacheKey()))

    def _render_key_for_source(
        self,
        image: ViewerImage,
        target_rect: QRect,
        source_cache_key: int,
        *,
        max_pixels: int | None = None,
    ) -> ViewerRenderKey:
        dpr = max(1.0, float(self.devicePixelRatioF()))
        rotation = 0 if image.pre_rotated else self.rotation_angle
        target_width = max(1, round(target_rect.width() * dpr))
        target_height = max(1, round(target_rect.height() * dpr))
        target_pixels = target_width * target_height
        animation_limit = max_pixels is not None
        if max_pixels is None and self.fit_mode == "manual_zoom":
            max_pixels = _MAX_EXACT_RENDER_PIXELS
        if max_pixels is not None and target_pixels > max_pixels:
            # Match the book runtime's temporary safety valve until manual
            # zoom becomes tiled.  Ordinary fit/actual-size rendering stays
            # exact; only a pathological monolithic artifact is bounded.
            scale = (max_pixels / target_pixels) ** 0.5
            target_width = max(1, round(target_width * scale))
            target_height = max(1, round(target_height * scale))
            if animation_limit and target_width * target_height > max_pixels:
                if target_width >= target_height:
                    target_width = max_pixels // target_height
                else:
                    target_height = max_pixels // target_width
        source_sized = False
        return ViewerRenderKey(
            image_id=image.image_id,
            source_cache_key=source_cache_key,
            target_width=target_width,
            target_height=target_height,
            mode=self.resampling_mode,
            rotation=rotation,
            device_pixel_ratio_milli=round(dpr * 1000),
            layout_generation=0 if source_sized else self._render_generation,
            source_generation=image.source_generation,
            source_identity=image.source_identity,
            split_range=image.split_range,
            smooth_transform=(
                self.smooth_scaling
                if (
                    self.resampling_mode == "standard"
                    and not source_sized
                )
                else True
            ),
            source_sized=source_sized,
            downscale_algorithm=(
                self.viewer_downscale_algorithm
                if self._use_explicit_resampling_policy
                else None
            ),
            upscale_algorithm=(
                self.viewer_upscale_algorithm
                if self._use_explicit_resampling_policy
                else None
            ),
        )

    def _refresh_current_render(self) -> None:
        if self._direct_display_mode:
            self._resize_render_timer.stop()
            self._deferred_render_target = None
            self.update()
            return
        deferred = self._deferred_render_target
        self._deferred_render_target = None
        pending = self._pending_display
        spread = (
            deferred[0]
            if deferred is not None
            else pending.spread if pending is not None else self._spread
        )
        images = list(
            deferred[1]
            if deferred is not None
            else pending.images if pending is not None else self._images
        )
        frame_token = (
            deferred[2]
            if deferred is not None and len(deferred) >= 3
            else pending.frame_token if pending is not None else None
        )
        self._invalidate_render_requests(clear_cache=False)
        if not images:
            self.update()
            return
        self._prepare_display(
            spread,
            images,
            frame_token=frame_token,
        )

    def _prepared_unit_key(
        self,
        spread: DisplaySpread,
        pages: list[ViewerImage] | tuple[ViewerImage, ...],
    ) -> PreparedDisplayUnitKey:
        layout = self._layout_for_images(spread, pages)
        render_keys = tuple(
            self._viewer_render_key(image, rect)
            for image, rect in zip(pages, layout.rects)
        )
        return PreparedDisplayUnitKey(
            spread_identity=tuple(
                (slot.page_index, slot.image_id) for slot in spread.slots
            ),
            image_ids=tuple(image.image_id for image in pages),
            render_keys=render_keys,
            layout_generation=self._render_generation,
        )

    def prepare_display_units(
        self,
        units: Iterable[
            tuple[
                int,
                DisplaySpread,
                list[ViewerImage] | None,
                bool,
            ]
        ],
    ) -> None:
        if self._direct_display_mode:
            return
        desired_by_identity: dict[
            tuple[tuple[int, str], ...],
            tuple[int, bool],
        ] = {}
        planned: dict[PreparedDisplayUnitKey, _PreparedUnitRequest] = {}
        for priority, spread, pages, protected in units:
            spread_identity = tuple(
                (slot.page_index, slot.image_id) for slot in spread.slots
            )
            normalized_priority = max(0, int(priority))
            previous_desired = desired_by_identity.get(spread_identity)
            if (
                previous_desired is None
                or normalized_priority < previous_desired[0]
            ):
                desired_by_identity[spread_identity] = (
                    normalized_priority,
                    bool(protected),
                )
            if pages is None:
                continue
            unit_key = self._prepared_unit_key(spread, pages)
            request = _PreparedUnitRequest(
                key=unit_key,
                spread=spread,
                images=tuple(pages),
                sources=tuple(image.qimage for image in pages),
                priority=normalized_priority,
                protected=bool(protected),
                failed_keys=set(),
            )
            existing = planned.get(unit_key)
            if existing is None or request.priority < existing.priority:
                planned[unit_key] = request

        planned_by_identity = {
            key.spread_identity: key for key in planned
        }
        self._prepared_units = OrderedDict(
            (key, unit)
            for key, unit in self._prepared_units.items()
            if (
                key.spread_identity in desired_by_identity
                and (
                    key.spread_identity not in planned_by_identity
                    or planned_by_identity[key.spread_identity] == key
                )
            )
        )
        retained_requests: dict[
            PreparedDisplayUnitKey,
            _PreparedUnitRequest,
        ] = {}
        for key, request in self._prepared_requests.items():
            desired = desired_by_identity.get(key.spread_identity)
            if (
                desired is None
                or (
                    key.spread_identity in planned_by_identity
                    and planned_by_identity[key.spread_identity] != key
                )
            ):
                continue
            request.priority, request.protected = desired
            retained_requests[key] = request
        self._prepared_requests = retained_requests

        for unit_key, request in sorted(
            planned.items(),
            key=lambda item: item[1].priority,
        ):
            if self._unit_render_keys_ready(unit_key.render_keys):
                self._store_prepared_unit(request)
                self._prepared_requests.pop(unit_key, None)
                continue
            self._prepared_requests[unit_key] = request

        pending_render_keys = (
            {
                key
                for key in self._pending_display.keys
                if key is not None
            }
            if self._pending_display is not None
            else set()
        )
        for request in sorted(
            self._prepared_requests.values(),
            key=lambda value: value.priority,
        ):
            # Decode and display preparation share the same one-worker Viewer
            # lane. Keep both stages in the coordinator's priority domain so a
            # newly requested display artifact cannot sit behind queued source
            # prefetch work merely because the old render pool used 0-100.
            queue_priority = (
                int(ImageWorkPriority.VIEWER_SPREAD_PARTNER)
                - request.priority
            )
            for source, render_key in zip(
                request.sources,
                request.key.render_keys,
            ):
                if (
                    render_key is not None
                    and render_key not in self._render_cache
                    and source is not None
                ):
                    self._queue_render(
                        source,
                        render_key,
                        priority=queue_priority,
                        allow_priority_decrease=(
                            render_key not in pending_render_keys
                        ),
                    )

        tracked_keys = (
            set(self._prepared_units)
            | set(self._prepared_requests)
        )
        self._prepared_unit_priorities = {
            key: desired_by_identity[key.spread_identity][0]
            for key in tracked_keys
            if key.spread_identity in desired_by_identity
        }
        self._protected_prepared_units = {
            key
            for key in tracked_keys
            if desired_by_identity.get(key.spread_identity, (0, False))[1]
        }
        allowed_render_keys = {
            key
            for request in self._prepared_requests.values()
            for key in request.key.render_keys
            if key is not None
        }
        pending = self._pending_display
        if pending is not None:
            allowed_render_keys.update(pending_render_keys)
        for task in tuple(self._render_tasks):
            if (
                task.key.purpose == "viewer"
                and task.key not in allowed_render_keys
                and self._try_take_render_task(task)
            ):
                self._discard_render_task(task)
        self._enforce_render_cache_limit()

    def _store_prepared_unit(
        self,
        request: _PreparedUnitRequest,
    ) -> None:
        images = tuple(
            replace(image, pixmap=None, qimage=None)
            for image in request.images
        )
        self._prepared_units[request.key] = _PreparedDisplayUnit(
            request.spread,
            images,
            request.key.render_keys,
        )
        self._prepared_units.move_to_end(request.key)

    def tracks_prepared_display_unit(
        self,
        spread: DisplaySpread,
        *,
        source_generation: int,
        source_identity: str,
    ) -> bool:
        if self._direct_display_mode:
            return False
        identity = tuple(
            (slot.page_index, slot.image_id) for slot in spread.slots
        )

        def matches(
            key: PreparedDisplayUnitKey,
            images: tuple[ViewerImage, ...],
        ) -> bool:
            return (
                key.spread_identity == identity
                and key.layout_generation == self._render_generation
                and all(
                    image.source_generation == int(source_generation)
                    and image.source_identity == str(source_identity)
                    for image in images
                )
                and all(
                    render_key is None
                    or render_key.mode == self.resampling_mode
                    for render_key in key.render_keys
                )
            )

        return any(
            matches(key, unit.images)
            for key, unit in self._prepared_units.items()
        ) or any(
            matches(key, request.images)
            for key, request in self._prepared_requests.items()
        )

    def prepared_display_is_ready(
        self,
        spread: DisplaySpread,
        *,
        source_generation: int,
        source_identity: str,
    ) -> bool:
        if self._direct_display_mode:
            return False
        identity = tuple(
            (slot.page_index, slot.image_id) for slot in spread.slots
        )
        return any(
            (
                key.spread_identity == identity
                and key.layout_generation == self._render_generation
                and all(
                    image.source_generation == int(source_generation)
                    and image.source_identity == str(source_identity)
                    for image in unit.images
                )
                and all(
                    render_key is None
                    or (
                        render_key.mode == self.resampling_mode
                        and render_key in self._render_cache
                    )
                    for render_key in key.render_keys
                )
            )
            for key, unit in self._prepared_units.items()
        )

    def has_pending_prepared_rendering(self) -> bool:
        if self._direct_display_mode:
            return False
        return bool(self._prepared_requests) or any(
            task.key.purpose == "viewer"
            for task in self._render_tasks
        )

    def apply_prepared_display(
        self,
        spread: DisplaySpread,
        *,
        source_generation: int,
        source_identity: str,
        frame_token: object | None = None,
    ) -> bool:
        if self._direct_display_mode:
            return False
        identity = tuple(
            (slot.page_index, slot.image_id) for slot in spread.slots
        )
        for unit_key, unit in reversed(self._prepared_units.items()):
            if (
                unit_key.spread_identity != identity
                or unit_key.layout_generation != self._render_generation
            ):
                continue
            render_keys = unit.render_keys
            concrete_keys = tuple(
                key for key in render_keys if key is not None
            )
            if (
                len(concrete_keys) != len(render_keys)
                or any(
                    key.source_generation != int(source_generation)
                    or key.source_identity != str(source_identity)
                    or key.mode != self.resampling_mode
                    for key in concrete_keys
                )
                or any(key not in self._render_cache for key in concrete_keys)
            ):
                continue
            self.supersede_pending_display()
            images = tuple(
                replace(
                    image,
                    pixmap=self._render_cache[key],
                    qimage=None,
                    display_prepared=True,
                )
                for image, key in zip(unit.images, concrete_keys)
            )
            # Resolution/refresh commits of this same source and unit retain
            # the lens. A page/book change must still fence every old result.
            if (
                identity != tuple(
                    (slot.page_index, slot.image_id) for slot in self._spread.slots
                )
                or any(
                    image.source_identity != str(source_identity)
                    for image in self._images
                )
            ):
                self.cancel_magnifier()
            self._display_request_generation += 1
            self._pending_display = None
            self._prepared_units.move_to_end(unit_key)
            self._commit_display(
                spread,
                images,
                frame_token=frame_token,
            )
            return True
        return False

    def supersede_pending_display(self) -> None:
        self._resize_render_timer.stop()
        self._deferred_render_target = None
        pending = self._pending_display
        if pending is None:
            return
        self._pending_display = None
        self._display_request_generation += 1
        pending_keys = {
            key for key in pending.keys if key is not None
        }
        prepared_keys = {
            key
            for request in self._prepared_requests.values()
            for key in request.key.render_keys
            if key is not None
        }
        for task in tuple(self._render_tasks):
            if (
                task.key in pending_keys
                and task.key not in prepared_keys
                and self._try_take_render_task(task)
            ):
                self._discard_render_task(task)

    def invalidate_prepared_displays(self) -> None:
        self._resize_render_timer.stop()
        self._deferred_render_target = None
        self._invalidate_render_requests(clear_cache=False)

    def attach_current_sources(
        self,
        pages: Iterable[ViewerImage],
    ) -> None:
        if self._direct_display_mode:
            return
        sources = {image.image_id: image for image in pages}
        if not sources:
            return
        attached: list[ViewerImage] = []
        for image in self._images:
            source = sources.get(image.image_id)
            if source is None or source.qimage is None:
                attached.append(image)
                continue
            attached.append(
                replace(
                    image,
                    qimage=QImage(source.qimage),
                    original_size=source.original_size,
                    rendered_size=source.rendered_size,
                    pre_rotated=source.pre_rotated,
                    source_generation=source.source_generation,
                    source_identity=source.source_identity,
                    split_range=source.split_range,
                    source_is_preview=source.source_is_preview,
                    is_vector=source.is_vector,
                )
            )
        self._images = attached

    def _prepare_display(
        self,
        spread: DisplaySpread,
        pages: list[ViewerImage],
        *,
        frame_token: object | None = None,
    ) -> None:
        if self._direct_display_mode:
            return
        if self._deferred_render_target is not None:
            # A page request arriving during resize debounce supersedes the
            # older viewport snapshot.  Otherwise the timer could revive an
            # empty or previous display after the new request was queued.
            self._deferred_render_target = (
                spread,
                tuple(pages),
                frame_token,
            )
        self._display_request_generation += 1
        request_generation = self._display_request_generation
        unit_key = self._prepared_unit_key(spread, pages)
        keys = unit_key.render_keys
        pending = _PendingDisplay(
            spread=spread,
            images=tuple(pages),
            keys=keys,
            generation=self._render_generation,
            request_generation=request_generation,
            failed_keys={},
            frame_token=frame_token,
        )
        self._pending_display = pending
        for task in tuple(self._render_tasks):
            if (
                task.key.purpose == "magnifier"
                and self._try_take_render_task(task)
            ):
                self._discard_render_task(task)
        missing = [
            (image.qimage, key)
            for image, key in zip(pages, keys)
            if key is not None
            and key not in self._render_cache
            and image.qimage is not None
        ]
        if not missing:
            self._commit_pending_display()
            return
        for source, key in missing:
            self._queue_render(
                source,
                key,
                priority=int(ImageWorkPriority.VIEWER_CURRENT),
            )

    def _pending_display_is_ready(self, pending: _PendingDisplay) -> bool:
        return all(
            key is None
            or key in self._render_cache
            or key in pending.failed_keys
            for key in pending.keys
        )

    def _commit_pending_display(self) -> None:
        pending = self._pending_display
        if (
            pending is None
            or pending.generation != self._render_generation
            or pending.request_generation != self._display_request_generation
            or not self._pending_display_is_ready(pending)
        ):
            return
        self._pending_display = None
        images = tuple(
            (
                replace(
                    image,
                    pixmap=None,
                    qimage=None,
                    error=pending.failed_keys[key],
                    loading=False,
                    display_prepared=False,
                )
                if key is not None and key in pending.failed_keys
                else image
            )
            for image, key in zip(pending.images, pending.keys)
        )
        self._commit_display(
            pending.spread,
            images,
            frame_token=pending.frame_token,
        )

    def _commit_display(
        self,
        spread: DisplaySpread,
        images: tuple[ViewerImage, ...],
        *,
        frame_token: object | None = None,
    ) -> None:
        self._spread = spread
        self._images = list(images)
        self._discard_stale_cached_generations()
        self._enforce_render_cache_limit()
        self._content_paint_ack_pending = True
        self.update()
        self._emit_frame_committed(
            spread,
            images,
            frame_token=frame_token,
        )
        self.displayCommitted.emit(
            tuple(image.image_id for image in images)
        )

    def _emit_frame_committed(
        self,
        spread: DisplaySpread,
        images: tuple[ViewerImage, ...],
        *,
        frame_token: object | None,
    ) -> None:
        self._presentation_frame_serial += 1
        self.frameCommitted.emit(
            ViewerFrameCommit(
                frame_token=frame_token,
                widget_frame_serial=self._presentation_frame_serial,
                spread_identity=tuple(
                    (slot.page_index, slot.image_id)
                    for slot in spread.slots
                ),
                page_indexes=tuple(
                    slot.page_index for slot in spread.slots
                ),
                image_ids=tuple(image.image_id for image in images),
                failed_page_indexes=tuple(
                    sorted(
                        {
                            image.page_index
                            for image in images
                            if image.error
                        }
                    )
                ),
            )
        )

    def _display_pixmap(self, image: ViewerImage) -> QPixmap | None:
        if image.pixmap is None:
            return None
        if (
            self.rotation_angle == 0
            or image.pre_rotated
            or image.display_prepared
        ):
            return image.pixmap
        transform = QTransform().rotate(self.rotation_angle)
        return image.pixmap.transformed(transform, Qt.TransformationMode.SmoothTransformation)

    def _queue_render(
        self,
        source: QImage,
        key: ViewerRenderKey,
        *,
        priority: int = 0,
        allow_priority_decrease: bool = False,
    ) -> None:
        # Book runtimes own normal display artifacts in direct mode.  The
        # magnifier is a separate NivisViewer UX projection over the committed
        # source QImage, so it still needs one page/zoom artifact job. Cursor
        # movement only changes the paint source rectangle and never returns
        # to this worker boundary.
        if self._direct_display_mode and key.purpose != "magnifier":
            return
        if self._render_pending.get(key) == self._render_generation:
            previous_priority = self._render_priorities.get(key, priority)
            task = self._render_task_by_key.get(key)
            if (
                priority == previous_priority
                or (
                    priority < previous_priority
                    and not allow_priority_decrease
                )
                or task is None
                or not self._try_take_render_task(task)
            ):
                return
            self._discard_render_task(task)
        self._render_pending[key] = self._render_generation
        self._render_priorities[key] = int(priority)
        task = ViewerRenderTask(source, key, self._render_generation)
        self._render_tasks.add(task)
        self._render_task_by_key[key] = task
        task.signals.completed.connect(
            lambda result, owned=task: self._on_render_completed(result, owned)
        )
        self._start_render_task(task, int(priority))

    def _start_render_task(
        self,
        task: ViewerRenderTask,
        priority: int,
    ) -> None:
        if self._direct_display_mode and task.key.purpose == "magnifier":
            # A magnifier artifact is an optional projection of an already
            # committed source. Keep it off the single book-runtime Viewer
            # lane so its one native resize cannot delay the next page.
            self._local_render_tasks.add(task)
            self._render_pool.start(task, int(priority))
        elif self._render_coordinator is not None:
            self._render_coordinator.start_viewer(task, int(priority))
        else:
            self._local_render_tasks.add(task)
            self._render_pool.start(task, int(priority))

    def _try_take_render_task(self, task: ViewerRenderTask) -> bool:
        if task not in self._local_render_tasks:
            if self._render_coordinator is None:
                return False
            return self._render_coordinator.try_take_viewer(task)
        try:
            return self._render_pool.tryTake(task)
        except RuntimeError:
            return False

    def _discard_render_task(self, task: ViewerRenderTask) -> None:
        self._render_tasks.discard(task)
        self._local_render_tasks.discard(task)
        key = getattr(task, "key", None)
        if key is not None and self._render_task_by_key.get(key) is task:
            self._render_task_by_key.pop(key, None)
            self._render_pending.pop(key, None)
            self._render_priorities.pop(key, None)

    def _on_render_completed(
        self,
        result: ViewerRenderResult,
        task: ViewerRenderTask,
    ) -> None:
        self._discard_render_task(task)
        if self._render_pending.get(result.key) == result.generation:
            self._render_pending.pop(result.key, None)
        if (
            result.generation != self._render_generation
        ):
            return
        pending = self._pending_display
        pending_accepts = (
            pending is not None
            and pending.generation == result.generation
            and result.key in pending.keys
        )
        prepared_accepts = tuple(
            request
            for request in self._prepared_requests.values()
            if result.key in request.key.render_keys
        )
        if result.image is None or result.error is not None:
            if (
                result.key.purpose == "magnifier"
                and (result.key == self._magnifier_key
                     or result.key in self._magnifier_spread_keys.values())
            ):
                self.cancel_magnifier()
                return
            if pending_accepts:
                pending.failed_keys[result.key] = (
                    result.error or tr('画像の表示準備に失敗しました。')
                )
                self._commit_pending_display()
            for request in prepared_accepts:
                request.failed_keys.add(result.key)
                self._prepared_requests.pop(request.key, None)
            if result.key.purpose == "viewer":
                self.renderWorkFinished.emit(result.key, False)
            return
        if result.key.purpose == "magnifier":
            spread_accepts = result.key in self._magnifier_spread_keys.values()
            if result.key != self._magnifier_key and not spread_accepts:
                return
            pixmap = QPixmap.fromImage(result.image)
            pixmap.setDevicePixelRatio(
                max(1.0, result.key.device_pixel_ratio_milli / 1000.0)
            )
            self._magnifier_pixmap = pixmap
            if spread_accepts:
                self._magnifier_spread_pixmaps[result.key.image_id] = pixmap
            self._magnifier_artifact_cache[result.key] = pixmap
            self._magnifier_artifact_cache.move_to_end(result.key)
            while self._magnifier_artifact_cache and (
                len(self._magnifier_artifact_cache) > 2
                or self._magnifier_retained_bytes() > _MAX_MAGNIFIER_CACHE_BYTES
            ):
                self._magnifier_artifact_cache.popitem(last=False)
            ready = not self._magnifier_spread_layout or all(
                image_id in self._magnifier_spread_pixmaps
                for _rect, image_id in self._magnifier_spread_layout
            )
            self.magnifier_selecting = not ready
            self.magnifier_active = ready
            if (
                not self._magnifier_waiting_for_pdf
                or result.key.source_cache_key
                != self._magnifier_pdf_source_key
            ):
                self._magnifier_waiting_for_pdf = False
            self.update()
            return

        if not pending_accepts and not prepared_accepts:
            return
        pixmap = QPixmap.fromImage(result.image)
        pixmap.setDevicePixelRatio(
            max(1.0, result.key.device_pixel_ratio_milli / 1000.0)
        )
        self._render_cache[result.key] = pixmap
        self._render_cache.move_to_end(result.key)
        self._last_rendered_by_image[result.key.image_id] = pixmap
        for request in prepared_accepts:
            if self._unit_render_keys_ready(request.key.render_keys):
                self._store_prepared_unit(request)
                self._prepared_requests.pop(request.key, None)
        if pending_accepts:
            self._commit_pending_display()
        self._enforce_render_cache_limit()
        self.renderCacheChanged.emit()
        self.renderWorkFinished.emit(result.key, True)

    def _unit_render_keys_ready(
        self,
        keys: tuple[ViewerRenderKey | None, ...],
    ) -> bool:
        return all(key is None or key in self._render_cache for key in keys)

    def _current_render_keys(self) -> set[ViewerRenderKey]:
        layout = self._layout_for_current_images()
        return {
            key
            for image, rect in zip(self._images, layout.rects)
            if (key := self._viewer_render_key(image, rect)) is not None
        }

    def _discard_stale_cached_generations(self) -> None:
        stale = tuple(
            key
            for key in self._render_cache
            if (
                not key.source_sized
                and key.layout_generation != self._render_generation
            )
        )
        for key in stale:
            pixmap = self._render_cache.pop(key)
            if self._last_rendered_by_image.get(key.image_id) is pixmap:
                self._last_rendered_by_image.pop(key.image_id, None)

    def _enforce_render_cache_limit(
        self,
        protected_keys: Iterable[ViewerRenderKey] = (),
    ) -> None:
        protected = set(protected_keys) | self._current_render_keys()
        pending = self._pending_display
        if pending is not None:
            protected.update(
                key for key in pending.keys if key is not None
            )
        for unit_key, request in self._prepared_requests.items():
            if unit_key not in self._protected_prepared_units:
                continue
            # A spread becomes reusable only after every page is ready. Keep
            # completed halves of current/near in-flight units until that
            # atomic request can either finish or be superseded.
            protected.update(
                key for key in request.key.render_keys if key is not None
            )
        for unit_key in self._protected_prepared_units:
            protected.update(
                key for key in unit_key.render_keys if key is not None
            )

        def cache_bytes() -> int:
            return sum(
                pixmap.width() * pixmap.height() * 4
                for pixmap in self._render_cache.values()
            )

        planned_render_keys = {
            key
            for unit_key in (
                set(self._prepared_units)
                | set(self._prepared_requests)
            )
            for key in unit_key.render_keys
            if key is not None
        }
        active_count_limit = max(
            self._render_cache_limit,
            len(planned_render_keys),
        )
        while (
            len(self._render_cache) > active_count_limit
            or cache_bytes() > self._render_cache_byte_limit
        ):
            far_unit = next(
                (
                    key
                    for key in sorted(
                        self._prepared_units,
                        key=lambda value: self._prepared_unit_priorities.get(
                            value,
                            99,
                        ),
                        reverse=True,
                    )
                    if key not in self._protected_prepared_units
                ),
                None,
            )
            removable_keys = (
                [
                    key
                    for key in far_unit.render_keys
                    if (
                        key is not None
                        and key in self._render_cache
                        and key not in protected
                    )
                ]
                if far_unit is not None
                else []
            )
            if far_unit is not None:
                # A spread is useful only while every page is ready.  Evict
                # the whole far display unit together instead of leaving one
                # orphaned half in the pixmap cache.
                self._prepared_units.pop(far_unit, None)
            if not removable_keys:
                far_request = next(
                    (
                        key
                        for key in sorted(
                            self._prepared_requests,
                            key=lambda value: self._prepared_unit_priorities.get(
                                value,
                                99,
                            ),
                            reverse=True,
                        )
                        if key not in self._protected_prepared_units
                        and {
                            render_key
                            for render_key in key.render_keys
                            if render_key is not None
                        }.isdisjoint(protected)
                    ),
                    None,
                )
                if far_request is not None:
                    # Do not leave an incomplete far spread waiting forever
                    # after one cached half is evicted. Drop its queued work
                    # and any completed halves as one unit; a later plan may
                    # request it again when it is near the current page.
                    self._prepared_requests.pop(far_request, None)
                    self._prepared_unit_priorities.pop(
                        far_request,
                        None,
                    )
                    request_keys = {
                        key
                        for key in far_request.render_keys
                        if key is not None
                    }
                    retained_keys = {
                        key
                        for unit_key in (
                            set(self._prepared_units)
                            | set(self._prepared_requests)
                        )
                        for key in unit_key.render_keys
                        if key is not None
                    }
                    cancel_only_keys = request_keys - retained_keys
                    for task in tuple(self._render_tasks):
                        if (
                            task.key in cancel_only_keys
                            and self._try_take_render_task(task)
                        ):
                            self._discard_render_task(task)
                    for key in cancel_only_keys:
                        pixmap = self._render_cache.pop(key, None)
                        if (
                            pixmap is not None
                            and self._last_rendered_by_image.get(
                                key.image_id
                            ) is pixmap
                        ):
                            self._last_rendered_by_image.pop(
                                key.image_id,
                                None,
                            )
                    continue
                removable = next(
                    (
                        key
                        for key in self._render_cache
                        if key not in protected
                    ),
                    None,
                )
                removable_keys = [] if removable is None else [removable]
            if not removable_keys:
                break
            for key in removable_keys:
                pixmap = self._render_cache.pop(key)
                if self._last_rendered_by_image.get(key.image_id) is pixmap:
                    self._last_rendered_by_image.pop(key.image_id, None)

    def _invalidate_render_requests(self, *, clear_cache: bool) -> None:
        self._retain_animation_display_slots(set())
        self._render_generation += 1
        self._pending_display = None
        self._display_request_generation += 1
        self._prepared_requests.clear()
        self._prepared_units.clear()
        self._prepared_unit_priorities.clear()
        self._protected_prepared_units.clear()
        self._deferred_render_target = None
        self._render_pending.clear()
        self._render_priorities.clear()
        self._render_task_by_key.clear()
        for task in tuple(self._render_tasks):
            if self._try_take_render_task(task):
                self._discard_render_task(task)
        if clear_cache:
            self._render_cache.clear()
            self._last_rendered_by_image.clear()

    def wait_for_rendering(self, msecs: int = 5000) -> bool:
        if self._render_coordinator is not None:
            return self._wait_for_owned_render_tasks(msecs)
        return self._render_pool.waitForDone(max(0, int(msecs)))

    def _wait_for_owned_render_tasks(self, msecs: int) -> bool:
        deadline = monotonic() + max(0, int(msecs)) / 1000
        for task in tuple(self._render_tasks):
            remaining = max(0.0, deadline - monotonic())
            if not task.finished.wait(remaining):
                return False
        return True

    def shutdown_rendering(self, msecs: int = 5000) -> bool:
        deadline = monotonic() + max(0, msecs) / 1000
        self.image_filter_projection.close()
        self._filter_notice_timer.stop()
        self._clear_filter_notice()
        self._resize_render_timer.stop()
        self._animation_timer.stop()
        self.cancel_magnifier()
        self._magnifier_artifact_cache.clear()
        self._invalidate_render_requests(clear_cache=True)
        if self._render_coordinator is not None and not self._wait_for_owned_render_tasks(msecs):
            return False
        self._render_pool.clear()
        return self._render_pool.waitForDone(max(0, round((deadline - monotonic()) * 1000)))

    def closeEvent(self, event: QCloseEvent) -> None:  # type: ignore[override]
        self.shutdown_rendering()
        super().closeEvent(event)

    def _draw_placeholder(self, painter: QPainter, rect: QRect, image: ViewerImage) -> None:
        painter.fillRect(rect, QColor("#151515"))
        if image.error:
            painter.setPen(QColor("#ff6b6b"))
            text = tr('読み込みエラー\nPage {p0}', p0=image.page_index + 1)
        else:
            painter.setPen(QColor("#888888"))
            text = tr('読み込み中...\nPage {p0}', p0=image.page_index + 1)
        inner = rect.adjusted(16, 16, -16, -16)
        painter.drawRect(rect.adjusted(0, 0, -1, -1))
        painter.drawText(inner, Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap, text)

    def _begin_magnifier_selection(self, position: QPoint) -> bool:
        hit = next(
            (
                (rect, image)
                for rect, image, painted_pixmap in reversed(self._last_image_layout)
                if rect.contains(position)
                and not painted_pixmap.isNull()
            ),
            None,
        )
        if hit is None:
            return False
        rect, image = hit
        self.magnifier_selecting = True
        self.magnifier_active = False
        self.magnifier_source_page = image.page_index
        self._magnifier_source_image_id = image.image_id
        self.magnifier_previous_view_state = {
            "fit_mode": self.fit_mode,
            "manual_zoom": self.manual_zoom,
            "pan": QPoint(self._pan),
        }
        self.magnifier_request_generation += 1
        self._magnifier_pixmap = None
        self._magnifier_key = None
        self._magnifier_waiting_for_pdf = False
        if all(page.rendered_size is not None and not page.is_vector for _, page, _ in self._last_image_layout):
            # QPixmap is implicitly shared. Entry retains only already painted
            # surfaces: no toImage, whole-page allocation, or resize job.
            self._pdf_loupe_fallbacks = {
                page.image_id: QPixmap(pixmap)
                for _, page, pixmap in self._last_image_layout
            }
        if len(self._last_image_layout) > 1:
            # Snapshot actual painted placement, including unequal sizes,
            # rotation, pan and the gutter. Never reconstruct a page order.
            self._magnifier_spread_layout = tuple(
                (QRectF(page_rect), page.image_id)
                for page_rect, page, _pixmap in self._last_image_layout
            )
            dpr = max(1.0, self.devicePixelRatioF())
            area = sum(r.width() * r.height() for r, _ in self._magnifier_spread_layout)
            self._magnifier_spread_zoom = min(
                self.magnifier_zoom,
                (_MAX_MAGNIFIER_ARTIFACT_PIXELS / max(1.0, area * dpr * dpr)) ** 0.5,
            )
        self._update_magnifier_selection(position, hit=(rect, image))
        return True

    def _update_magnifier_selection(
        self,
        position: QPoint,
        *,
        hit: tuple[QRect, ViewerImage] | None = None,
    ) -> None:
        if not (self.magnifier_selecting or self.magnifier_active):
            return
        if self._magnifier_spread_layout:
            zoom = self._magnifier_spread_zoom
            width, height = self.width() / zoom, self.height() / zoom
            self.magnifier_source_rect = QRectF(
                position.x() - width / 2,
                position.y() - height / 2,
                width, height,
            )
            if not self.magnifier_allow_outside_image:
                bounds = QRectF()
                for rect, _image_id in self._magnifier_spread_layout:
                    bounds = bounds.united(rect)

                def origin(center: float, start: float, extent: float, crop: float) -> float:
                    if crop >= extent:
                        return start + (extent - crop) / 2
                    return max(start, min(center - crop / 2, start + extent - crop))

                self.magnifier_source_rect.moveTo(
                    origin(position.x(), bounds.left(), bounds.width(), width),
                    origin(position.y(), bounds.top(), bounds.height(), height),
                )
            self._magnifier_selection_rect = self.magnifier_source_rect.toAlignedRect()
            self.update()
            return
        if hit is None:
            hit = next(
                (
                    (rect, image)
                    for rect, image, _pixmap in self._last_image_layout
                    if image.image_id == self._magnifier_source_image_id
                ),
                None,
            )
        if hit is None:
            self.cancel_magnifier()
            return
        image_rect, image = hit
        source_size = self._rotated_source_size(image)
        if source_size.isEmpty():
            self.cancel_magnifier()
            return

        screen_scale_x = image_rect.width() / max(1, source_size.width())
        screen_scale_y = image_rect.height() / max(1, source_size.height())
        crop_width = max(
            1.0,
            self.width() / max(0.0001, screen_scale_x * self.magnifier_zoom),
        )
        crop_height = max(
            1.0,
            self.height() / max(0.0001, screen_scale_y * self.magnifier_zoom),
        )
        if not self.magnifier_allow_outside_image:
            crop_width = min(source_size.width(), crop_width)
            crop_height = min(source_size.height(), crop_height)
        target_aspect = self.width() / max(1, self.height())
        if crop_width / max(1.0, crop_height) > target_aspect:
            crop_width = crop_height * target_aspect
        else:
            crop_height = crop_width / max(0.0001, target_aspect)

        relative_x = (
            position.x() - image_rect.left()
        ) / max(1, image_rect.width())
        relative_y = (
            position.y() - image_rect.top()
        ) / max(1, image_rect.height())
        # Keep the pointer anchor continuous across page edges. Normalized
        # coordinates intentionally extend beyond [0, 1]; painting clips the
        # page while preserving the scale and fills the rest with background.
        center_x = relative_x * source_size.width()
        center_y = relative_y * source_size.height()
        left = center_x - crop_width / 2
        top = center_y - crop_height / 2
        if not self.magnifier_allow_outside_image:
            left = min(max(0.0, left), max(0.0, source_size.width() - crop_width))
            top = min(max(0.0, top), max(0.0, source_size.height() - crop_height))
        source_rect = QRectF(left, top, crop_width, crop_height)
        self.magnifier_source_rect = source_rect
        self._magnifier_source_normalized = QRectF(
            source_rect.left() / source_size.width(),
            source_rect.top() / source_size.height(),
            source_rect.width() / source_size.width(),
            source_rect.height() / source_size.height(),
        )
        self._magnifier_selection_rect = QRect(
            round(image_rect.left() + source_rect.left() * screen_scale_x),
            round(image_rect.top() + source_rect.top() * screen_scale_y),
            max(1, round(source_rect.width() * screen_scale_x)),
            max(1, round(source_rect.height() * screen_scale_y)),
        )
        self.update()

    def _rotated_source_size(self, image: ViewerImage) -> QSize:
        size = (
            QSize(image.split_range[2], image.split_range[3])
            if image.split_range is not None
            else (
                image.qimage.size()
                if image.qimage is not None
                else (
                    QSize(*(image.rendered_size or image.original_size))
                    if image.rendered_size is not None or image.original_size is not None
                    else QSize()
                )
            )
        )
        if not image.pre_rotated and self.rotation_angle in {90, 270}:
            return QSize(size.height(), size.width())
        return size

    def _magnifier_image(self) -> ViewerImage | None:
        return next(
            (
                image
                for image in self._images
                if image.page_index == self.magnifier_source_page
                and image.image_id == self._magnifier_source_image_id
            ),
            None,
        )

    def _request_magnifier_render(self, *, allow_pdf_request: bool = True) -> None:
        if self._pdf_loupe_fallbacks:
            self._request_pdf_loupe_artifacts()
            return
        if self._magnifier_spread_layout:
            self._request_spread_magnifier_render(allow_promotion=allow_pdf_request)
            return
        image = self._magnifier_image()
        source_rect = self.magnifier_source_rect
        if image is None or source_rect is None:
            self.cancel_magnifier()
            return

        source_size = self._rotated_source_size(image)
        dpr = max(1.0, float(self.devicePixelRatioF()))
        normalized_width = source_rect.width() / max(1, source_size.width())
        normalized_height = source_rect.height() / max(1, source_size.height())
        target_width = max(
            1,
            round(self.width() * dpr / max(0.0001, normalized_width)),
        )
        target_height = max(
            1,
            round(self.height() * dpr / max(0.0001, normalized_height)),
        )
        target_pixels = target_width * target_height
        if target_pixels > _MAX_MAGNIFIER_ARTIFACT_PIXELS:
            scale = (_MAX_MAGNIFIER_ARTIFACT_PIXELS / target_pixels) ** 0.5
            target_width = max(1, round(target_width * scale))
            target_height = max(1, round(target_height * scale))

        if image.qimage is None:
            if (
                self._magnifier_waiting_for_pdf
                and self._magnifier_pdf_source_key == 0
            ):
                return
            self._magnifier_waiting_for_pdf = True
            self._magnifier_pdf_source_key = 0
            signal = (
                self.magnifierPdfResolutionRequested
                if image.rendered_size is not None and not image.is_vector
                else self.magnifierSourceResolutionRequested
            )
            signal.emit(
                image.page_index,
                QSize(target_width, target_height),
            )
            self.update()
            return

        promotion = None
        vector_needs_render = True
        if image.is_vector:
            from .vector_image_decoder import target_size
            required = target_size(image.original_size, (target_width, target_height))
            vector_needs_render = image.qimage.width() < required[0] or image.qimage.height() < required[1]
        if allow_pdf_request and image.source_is_preview and vector_needs_render:
            source_key = int(image.qimage.cacheKey())
            if not (
                self._magnifier_waiting_for_pdf
                and self._magnifier_pdf_source_key == source_key
            ):
                self._magnifier_waiting_for_pdf = True
                self._magnifier_pdf_source_key = source_key
                promotion = self.magnifierSourceResolutionRequested, QSize(target_width, target_height)

        elif allow_pdf_request and image.rendered_size is not None and not image.is_vector:
            required_width = max(
                source_size.width(),
                target_width,
            )
            required_height = max(
                source_size.height(),
                target_height,
            )
            if (
                required_width > source_size.width()
                or required_height > source_size.height()
            ):
                source_key = int(image.qimage.cacheKey())
                if not (
                    self._magnifier_waiting_for_pdf
                    and self._magnifier_pdf_source_key == source_key
                ):
                    self._magnifier_waiting_for_pdf = True
                    self._magnifier_pdf_source_key = source_key
                    promotion = self.magnifierPdfResolutionRequested, QSize(required_width, required_height)

        rotation = 0 if image.pre_rotated else self.rotation_angle
        key = ViewerRenderKey(
            image_id=image.image_id,
            source_cache_key=int(image.qimage.cacheKey()),
            target_width=target_width,
            target_height=target_height,
            mode=self.magnifier_resampling_mode,
            rotation=rotation,
            device_pixel_ratio_milli=round(dpr * 1000),
            crop=None,
            purpose="magnifier",
            # Artifact validity belongs to source/layout/algorithm identity.
            # Session staleness is fenced by ``_magnifier_key`` and the
            # Widget render generation, so cursor movement never changes this
            # reusable key.
            request_generation=0,
            split_range=image.split_range,
            downscale_algorithm=(
                self.magnifier_downscale_algorithm
                if self._use_explicit_resampling_policy
                else None
            ),
            upscale_algorithm=(
                self.magnifier_upscale_algorithm
                if self._use_explicit_resampling_policy
                else None
            ),
        )
        self._ensure_magnifier_animation(image, key)
        if (
            key == self._magnifier_key
            and (
                self._magnifier_pixmap is not None
                or key in self._render_pending
            )
        ):
            return
        self.magnifier_request_generation += 1
        for task in tuple(self._render_tasks):
            if task.key.purpose != "magnifier" or task.key == key:
                continue
            if self._try_take_render_task(task):
                self._discard_render_task(task)
        self._magnifier_key = key
        cached = self._magnifier_artifact_cache.get(key)
        if cached is not None:
            self._magnifier_artifact_cache.move_to_end(key)
            self._magnifier_pixmap = cached
            self.magnifier_selecting = False
            self.magnifier_active = True
            self.update()
        else:
            self._queue_render(
                image.qimage,
                key,
                priority=int(ImageWorkPriority.VIEWER_INTERACTIVE_RERENDER),
            )
        # Promotion can synchronously commit a prepared display or cancel the
        # lens. Install the fallback first and never overwrite that newer state.
        if promotion is not None:
            signal, size = promotion
            signal.emit(image.page_index, size)

    def _magnifier_retained_bytes(self) -> int:
        retained = list(self._magnifier_artifact_cache.values())
        retained.extend(self._magnifier_spread_pixmaps.values())
        if self._magnifier_pixmap is not None:
            retained.append(self._magnifier_pixmap)
        unique = {pixmap.cacheKey(): pixmap for pixmap in retained}
        return sum(pixmap.width() * pixmap.height() * 4 for pixmap in unique.values())

    def _request_spread_magnifier_render(self, *, allow_promotion: bool) -> None:
        """Prepare page artifacts in one displayed-spread coordinate space.

        ZipPlaFork ViewerForm.bwMagnifierMaker_DoWork uses per-page canvases
        and offsets too; see docs/ZIPPLAFORK_COMPARISON.md for provenance.
        The retained painted tier is a coherent fallback while source
        hydration runs through the existing book/cache authority.
        """
        images = {image.image_id: image for image in self._images}
        if any(image_id not in images for _, image_id in self._magnifier_spread_layout):
            self.cancel_magnifier()
            return
        painted = {image.image_id: pixmap for _, image, pixmap in self._last_image_layout}
        dpr = max(1.0, self.devicePixelRatioF())
        promotions = []
        for rect, image_id in self._magnifier_spread_layout:
            image = images[image_id]
            source = image.qimage
            fallback = source is None
            if fallback:
                pixmap = painted.get(image_id)
                if pixmap is None:
                    continue
                # Identify the retained painted tier without transferring it.
                # Reuse requires the full policy/size key, not just a page ID.
                source_key = int(pixmap.cacheKey())
            else:
                source_key = int(source.cacheKey())
            width = max(1, round(rect.width() * self._magnifier_spread_zoom * dpr))
            height = max(1, round(rect.height() * self._magnifier_spread_zoom * dpr))
            key = ViewerRenderKey(
                image_id=image_id, source_cache_key=source_key,
                target_width=width, target_height=height,
                mode=self.magnifier_resampling_mode,
                rotation=0 if fallback or image.pre_rotated else self.rotation_angle,
                device_pixel_ratio_milli=round(dpr * 1000),
                crop=None, purpose="magnifier", request_generation=0,
                split_range=None if fallback else image.split_range,
                downscale_algorithm=self.magnifier_downscale_algorithm if self._use_explicit_resampling_policy else None,
                upscale_algorithm=self.magnifier_upscale_algorithm if self._use_explicit_resampling_policy else None,
            )
            self._magnifier_spread_keys[image_id] = key
            if not fallback:
                self._ensure_magnifier_animation(image, key)
            cached = self._magnifier_artifact_cache.get(key)
            if cached is not None:
                self._magnifier_spread_pixmaps[image_id] = cached
            elif key not in self._render_pending:
                if fallback:
                    # Transfer only on an actual artifact miss. This is not
                    # file decoding; resampling stays on the existing worker.
                    source = pixmap.toImage()
                self._queue_render(source, key, priority=int(ImageWorkPriority.VIEWER_INTERACTIVE_RERENDER))
            if allow_promotion:
                if fallback or image.source_is_preview or image.rendered_size is not None:
                    previous = self._magnifier_spread_promotions.get(image_id)
                    pdf = image.rendered_size is not None and not image.is_vector
                    # Raster hydration already requests the full source once.
                    # PDF resolution is target-sized, so a larger zoom needs
                    # an upgrade; policy-only changes/repeated targets do not.
                    if previous is None or ((pdf or image.is_vector) and (
                        width > previous.width() or height > previous.height()
                    )):
                        target = QSize(
                            max(width, previous.width() if previous else 0),
                            max(height, previous.height() if previous else 0),
                        )
                        self._magnifier_spread_promotions[image_id] = target
                        if image.is_vector and self.rotation_angle in {90, 270}:
                            target = QSize(target.height(), target.width())
                        if image.is_vector and image.split_range and image.qimage is not None:
                            target.setWidth(round(target.width() * image.qimage.width() / max(1, image.split_range[2])))
                        promotions.append((image.page_index, target, pdf))
        ready = all(image_id in self._magnifier_spread_pixmaps for _, image_id in self._magnifier_spread_layout)
        for task in tuple(self._render_tasks):
            if task.key.purpose == "magnifier" and task.key not in self._magnifier_spread_keys.values():
                if self._try_take_render_task(task):
                    self._discard_render_task(task)
        self.magnifier_active = ready
        self.magnifier_selecting = not ready
        self.update()
        # Signals can synchronously refresh the displayed unit. Install all
        # keys first; membership and normal render-generation gates fence it.
        for page, size, pdf in promotions:
            if not self._magnifier_spread_layout:
                break
            if pdf:
                self.magnifierPdfResolutionRequested.emit(page, size)
            else:
                self.magnifierSourceResolutionRequested.emit(page, size)

    def resume_magnifier_after_source_render(self) -> None:
        self._resume_magnifier_after_pdf_render()

    def _resume_magnifier_after_pdf_render(self) -> None:
        if self._pdf_loupe_fallbacks:
            # Normal-fit source hydration must not replace the independent
            # loupe artifacts or change its snapshot/normalized pointer anchor.
            return
        if self._magnifier_spread_layout:
            self._request_spread_magnifier_render(allow_promotion=False)
            return
        image = self._magnifier_image()
        normalized = self._magnifier_source_normalized
        if (
            image is None
            or image.qimage is None
            or normalized is None
            or int(image.qimage.cacheKey()) == self._magnifier_pdf_source_key
        ):
            return
        source_size = self._rotated_source_size(image)
        self.magnifier_source_rect = QRectF(
            normalized.left() * source_size.width(),
            normalized.top() * source_size.height(),
            normalized.width() * source_size.width(),
            normalized.height() * source_size.height(),
        )
        self._magnifier_waiting_for_pdf = False
        self._request_magnifier_render(allow_pdf_request=False)

    def _merge_magnifier_deadline(self, deadline: float | None) -> None:
        if deadline is None:
            return
        current = self._magnifier_animation_deadline
        self._magnifier_animation_deadline = (
            deadline if current is None else min(current, deadline)
        )

    def _draw_magnifier(self, painter: QPainter, now: float | None = None) -> None:
        now = monotonic() if now is None else now
        if self.magnifier_active and self._pdf_loupe_fallbacks:
            self._draw_pdf_loupe(painter)
            return
        if self.magnifier_active and self._magnifier_spread_layout:
            crop = self.magnifier_source_rect
            if crop is None:
                return
            painter.fillRect(self.rect(), self.background_color)
            zoom = self._magnifier_spread_zoom
            for rect, image_id in self._magnifier_spread_layout:
                pixmap = self._magnifier_spread_pixmaps.get(image_id)
                if pixmap is not None:
                    # Artifacts are already enlarged by the worker. Pointer
                    # movement only translates them; no decode/resize request.
                    origin = QPointF(
                        (rect.x() - crop.x()) * zoom,
                        (rect.y() - crop.y()) * zoom,
                    )
                    frame, deadline = self._magnifier_animation_frame(
                        image_id, self._magnifier_spread_keys.get(image_id), now,
                    )
                    self._merge_magnifier_deadline(deadline)
                    source = frame if frame is not None else pixmap
                    corrected = self._magnifier_filtered(image_id, source, animated=frame is not None)
                    if corrected is not None:
                        painter.drawImage(QRectF(origin, source.deviceIndependentSize()), corrected)
                    elif frame is not None:
                        painter.drawImage(origin, frame)
                    else:
                        painter.drawPixmap(origin, pixmap)
            self._draw_magnifier_animation_notice(
                painter, [image_id for _, image_id in self._magnifier_spread_layout],
            )
            return
        if self.magnifier_active and self._magnifier_pixmap is not None:
            normalized = self._magnifier_source_normalized
            if normalized is None:
                return
            frame, deadline = self._magnifier_animation_frame(
                self._magnifier_source_image_id, self._magnifier_key, now,
            )
            self._merge_magnifier_deadline(deadline)
            source = frame if frame is not None else self._magnifier_pixmap
            corrected = self._magnifier_filtered(self._magnifier_source_image_id, source, animated=frame is not None)
            self._draw_single_magnifier_page(
                painter, corrected if corrected is not None else source, normalized,
            )
            self._draw_magnifier_animation_notice(painter, [self._magnifier_source_image_id])
            return
        if self.magnifier_selecting and self._magnifier_selection_rect is not None:
            painter.fillRect(
                self._magnifier_selection_rect,
                QColor(80, 170, 255, 48),
            )
            pen = QPen(QColor("#f0f7ff"))
            pen.setWidth(2)
            painter.setPen(pen)
            painter.drawRect(self._magnifier_selection_rect.adjusted(0, 0, -1, -1))

    def _magnifier_filtered(self, image_id, source, *, animated=False):
        key = self._magnifier_spread_keys.get(image_id) or self._magnifier_key
        return self.image_filter_projection.select(
            ("magnifier", image_id, key), source, magnifier=True, animated=animated,
        )

    def _draw_magnifier_animation_notice(
        self,
        painter: QPainter,
        image_ids: Iterable[str | None],
    ) -> None:
        skipped = [
            self._magnifier_animation_skipped[image_id]
            for image_id in image_ids
            if image_id in self._magnifier_animation_skipped
        ]
        if not skipped:
            return
        needed = max(item[0] for item in skipped)
        limit = skipped[0][1]
        text = tr('メモリ上限のため、ルーペ内のアニメーションは1コマ目で停止中（必要 約{p0} MiB／上限 {p1} MiB）', p0=f"{needed:,}", p1=f"{limit:,}")
        painter.save()
        metrics = painter.fontMetrics()
        margin, pad = 10, 8
        width = min(self.width() - 2 * margin, metrics.horizontalAdvance(text) + 2 * pad)
        box = QRect(margin, margin, max(1, width), 0)
        bounds = metrics.boundingRect(
            box.adjusted(pad, 0, -pad, 0), int(Qt.TextFlag.TextWordWrap), text,
        )
        box.setHeight(bounds.height() + 2 * pad - 2)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(0, 0, 0, 170))
        painter.drawRoundedRect(box, 6, 6)
        painter.setPen(QColor("#ffd27a"))
        painter.drawText(
            box.adjusted(pad, pad - 1, -pad, -pad + 1),
            int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter | Qt.TextFlag.TextWordWrap),
            text,
        )
        painter.restore()

    def _draw_single_magnifier_page(
        self, painter: QPainter, pixmap: QPixmap | QImage, normalized: QRectF,
    ) -> None:
        painter.fillRect(self.rect(), self.background_color)
        # Clip both source and destination together: clipping only the source
        # would stretch the remaining edge pixels across the whole viewport.
        visible = normalized.intersected(QRectF(0, 0, 1, 1))
        if visible.isEmpty():
            return
        target = QRectF(
            (visible.x() - normalized.x()) / normalized.width() * self.width(),
            (visible.y() - normalized.y()) / normalized.height() * self.height(),
            visible.width() / normalized.width() * self.width(),
            visible.height() / normalized.height() * self.height(),
        )
        source = QRectF(
            visible.x() * pixmap.width(), visible.y() * pixmap.height(),
            visible.width() * pixmap.width(), visible.height() * pixmap.height(),
        )
        if isinstance(pixmap, QImage):
            painter.drawImage(target, pixmap, source)
        else:
            painter.drawPixmap(target, pixmap, source)

    def _request_pdf_loupe_artifacts(self) -> None:
        dpr = max(1.0, self.devicePixelRatioF())
        if self._magnifier_spread_layout:
            area = sum(rect.width() * rect.height() for rect, _ in self._magnifier_spread_layout)
            zoom = min(self.magnifier_zoom,
                       (_MAX_MAGNIFIER_ARTIFACT_PIXELS / max(1., area * dpr * dpr)) ** .5)
            if not math.isclose(zoom, self._magnifier_spread_zoom):
                self._magnifier_spread_zoom = zoom
                position = self._mouse_pos or self._magnifier_selection_rect.center()
                self._update_magnifier_selection(position)
            targets = {
                image_id: (max(1, round(rect.width() * self._magnifier_spread_zoom * dpr)),
                           max(1, round(rect.height() * self._magnifier_spread_zoom * dpr)))
                for rect, image_id in self._magnifier_spread_layout
            }
        else:
            normalized = self._magnifier_source_normalized
            if normalized is None:
                return
            width = max(1, round(self.width() * dpr / max(.0001, normalized.width())))
            height = max(1, round(self.height() * dpr / max(.0001, normalized.height())))
            scale = min(1., (_MAX_MAGNIFIER_ARTIFACT_PIXELS / (width * height)) ** .5)
            targets = {self._magnifier_source_image_id: (max(1, round(width * scale)),
                                                       max(1, round(height * scale)))}
        promotions = []
        for image in self._images:
            if image.image_id not in targets:
                continue
            width, height = targets[image.image_id]
            key = ViewerRenderKey(
                image_id=image.image_id, source_cache_key=0,
                target_width=width, target_height=height,
                mode=self.magnifier_resampling_mode, rotation=self.rotation_angle,
                device_pixel_ratio_milli=round(dpr * 1000), purpose="magnifier",
                source_identity=image.source_identity,
                downscale_algorithm=(self.magnifier_downscale_algorithm
                                     if self._use_explicit_resampling_policy else None),
                upscale_algorithm=(self.magnifier_upscale_algorithm
                                   if self._use_explicit_resampling_policy else None),
            )
            if self._pdf_loupe_requests.get(image.image_id) != key:
                self._pdf_loupe_requests[image.image_id] = key
                previous = self._pdf_loupe_ready.pop(image.image_id, None)
                if previous is not None:
                    self._pdf_loupe_fallbacks[image.image_id] = previous
                promotions.append((image.page_index, QSize(width, height)))
        # Even a blocked PDF service or resize worker cannot delay entry.
        self.magnifier_active = True
        self.magnifier_selecting = False
        self.update()
        for page_index, size in promotions:
            if not self._pdf_loupe_requests:
                break
            self.magnifierPdfResolutionRequested.emit(page_index, size)

    def apply_pdf_loupe_artifact(self, key: ViewerRenderKey, pixmap: QPixmap) -> bool:
        if (not self.magnifier_active
                or self._pdf_loupe_requests.get(key.image_id) != key):
            return False
        self._pdf_loupe_ready[key.image_id] = pixmap
        for _, image, normal in self._last_image_layout:
            if image.image_id == key.image_id:
                self._pdf_loupe_fallbacks[key.image_id] = QPixmap(normal)
                break
        self.update()
        return True

    def _draw_pdf_loupe(self, painter: QPainter) -> None:
        # Only the visible destination is sampled. Temporary enlargement uses
        # a cheap paint transform, never a new whole-page scaled QPixmap.
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, False)
        if self._magnifier_spread_layout:
            crop = self.magnifier_source_rect
            if crop is not None:
                painter.fillRect(self.rect(), self.background_color)
                zoom = self._magnifier_spread_zoom
                for rect, image_id in self._magnifier_spread_layout:
                    pixmap = self._pdf_loupe_ready.get(image_id, self._pdf_loupe_fallbacks[image_id])
                    target = QRectF((rect.x() - crop.x()) * zoom, (rect.y() - crop.y()) * zoom,
                                    rect.width() * zoom, rect.height() * zoom)
                    visible = target.intersected(QRectF(self.rect()))
                    if visible.isEmpty():
                        continue
                    corrected = self._magnifier_filtered(image_id, pixmap)
                    image = corrected if corrected is not None else pixmap
                    source = QRectF((visible.x() - target.x()) / target.width() * image.width(),
                                    (visible.y() - target.y()) / target.height() * image.height(),
                                    visible.width() / target.width() * image.width(),
                                    visible.height() / target.height() * image.height())
                    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform,
                                          image_id in self._pdf_loupe_ready)
                    if corrected is not None:
                        painter.drawImage(visible, corrected, source)
                    else:
                        painter.drawPixmap(visible, pixmap, source)
        else:
            normalized = self._magnifier_source_normalized
            image_id = self._magnifier_source_image_id
            if normalized is not None and image_id in self._pdf_loupe_fallbacks:
                pixmap = self._pdf_loupe_ready.get(image_id, self._pdf_loupe_fallbacks[image_id])
                painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform,
                                      image_id in self._pdf_loupe_ready)
                corrected = self._magnifier_filtered(image_id, pixmap)
                self._draw_single_magnifier_page(painter, corrected if corrected is not None else pixmap, normalized)
        painter.restore()

    def _draw_gesture_trail(self, painter: QPainter) -> None:
        if (
            not self.mouse_gesture_show_trail
            or not self.mouse_gestures_enabled
            or not self._right_button_down
            or not self._gesture_recognizer.pattern
            or len(self._gesture_trail) < 2
        ):
            return
        draw_gesture_trail(painter, self._gesture_trail)
