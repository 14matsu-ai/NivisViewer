from dataclasses import replace
from io import BytesIO
import sys
from threading import Event
from types import SimpleNamespace
from zipfile import ZipFile

from PIL import Image
import pytest
from PySide6.QtCore import QThreadPool, Qt
from PySide6.QtGui import QColor, QImage
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QCheckBox, QComboBox, QDialog, QInputDialog, QLineEdit, QMenu, QPushButton, QWidget

from app import browser_window, viewer_filter_render
from app.config_manager import ConfigManager
from app.i18n import tr
from app.viewer_filter_render import ViewerFilterProjection, filter_qimage
from app.viewer_commands import FIT_WINDOW, TOGGLE_FULLSCREEN
from app.viewer_image_filters import (
    FILTER_LIMITS, FOLDERS, FOLDER_FILTER_DISABLED, LEGACY_PRESET, ORIGINAL, SCOPE, ImageFilter, ViewerFilterState,
    assign_filter_slot, assign_folder_filter, filter_presets, filter_slots,
    folder_filter_for, save_filter_preset,
)
from tests.test_application_controller import (
    close_controller, finish_viewer_open, make_controller, wait_until,
)


def new_config(tmp_path):
    config = ConfigManager(tmp_path / "config.json")
    config.load()
    return config


def test_saved_presets_and_folder_priorities_survive_a_new_profile_session(tmp_path):
    config = new_config(tmp_path)
    config.apply({"brightness": .75, "contrast": 1.4, "gamma": 2.1}, save=True)
    saved = filter_presets(config)[LEGACY_PRESET]
    assert (saved.values.brightness, saved.values.contrast, saved.values.gamma) == (75, 140, 210)
    root, child = tmp_path / "お気に入り", tmp_path / "お気に入り" / "子"
    auto = save_filter_preset(config, "夜", saved.values, LEGACY_PRESET)
    manual = save_filter_preset(config, "昼", replace(ORIGINAL, saturation=120))
    assert save_filter_preset(config, "夜用", saved.values, auto) == auto
    assign_folder_filter(config, root, auto, recursive=True)
    assign_folder_filter(config, child, manual)
    assign_filter_slot(config, 1, auto)
    assign_filter_slot(config, 1, manual)
    assert folder_filter_for(config, child) == manual
    assert folder_filter_for(config, child / "孫") == auto
    assert folder_filter_for(config, tmp_path / "お気に入り別") is None

    state = ViewerFilterState(config)
    state.open_book(root / "1.cbz", folder=root)
    assert state.preset_id == auto
    state.apply(filter_presets(config)[manual].values, manual)
    assert state.preset_id == manual
    assert not state.open_book(root / "1.cbz", folder=root)  # F5/same book
    assert state.preset_id == manual
    state.open_book(root / "2.cbz", folder=root)
    assert state.preset_id == auto

    config.apply({SCOPE: "application"}, save=True)
    state.apply(filter_presets(config)[manual].values, manual)
    another_viewer = ViewerFilterState(config)
    another_viewer.open_book(root / "3.cbz", folder=root)
    assert another_viewer.preset_id == manual
    another_viewer.clear()
    assert another_viewer.values == ORIGINAL
    assert not another_viewer.open_book(root / "3.cbz", folder=root)
    assert another_viewer.values == ORIGINAL
    another_viewer.open_book(root / "4.cbz", folder=root)
    assert another_viewer.preset_id == auto

    state.apply(filter_presets(config)[manual].values, manual)
    reloaded = new_config(tmp_path)
    assert filter_slots(reloaded) == {"1": manual}
    assert filter_presets(reloaded)[auto].name == "夜用"
    assert reloaded.get(FOLDERS) == config.get(FOLDERS)
    after_restart = ViewerFilterState(reloaded)
    after_restart.open_book(root / "5.cbz", folder=root)
    assert after_restart.preset_id == auto


def test_favorite_folder_menu_assigns_includes_children_and_clears(qapp, tmp_path, monkeypatch):
    controller = make_controller(tmp_path / "profile", qapp)
    config = controller.config
    favorite = tmp_path / "作品"
    favorite.mkdir()
    config.set("last_browser_path", str(tmp_path))
    preset = save_filter_preset(config, "暖色", replace(ORIGINAL, temperature=25))

    def approve(dialog):
        combo = dialog.findChild(QComboBox)
        combo.setCurrentIndex(combo.findData(preset))
        dialog.findChild(QCheckBox).setChecked(True)
        return QDialog.DialogCode.Accepted

    def clear(dialog):
        combo = dialog.findChild(QComboBox)
        assert combo.currentData() == preset
        assert dialog.findChild(QCheckBox).isChecked()
        combo.setCurrentIndex(combo.findData(None))
        return QDialog.DialogCode.Accepted

    class FilterTestMenu(QMenu):
        def exec(self, *_args):
            return next(action for action in self.actions() if action.text() == tr("フォルダーの画像フィルター…"))

    monkeypatch.setattr(browser_window, "QMenu", FilterTestMenu)
    try:
        browser = controller.show_browser_window()
        browser.add_browser_bookmark(favorite, item_type="folder")
        qapp.processEvents()
        item = browser.folder_bookmark_model.index(0, 0)
        position = browser.favorite_view.visualRect(item).center()
        assert browser.favorite_view.indexAt(position) == item
        monkeypatch.setattr(QDialog, "exec", approve)
        browser._show_folder_bookmark_context_menu(position)
        assert folder_filter_for(config, favorite / "子フォルダー") == preset
        monkeypatch.setattr(QDialog, "exec", clear)
        browser._show_folder_bookmark_context_menu(position)
        assert folder_filter_for(config, favorite / "子フォルダー") is None
    finally:
        close_controller(controller, qapp)


def test_top_favorites_menu_edits_the_current_folder_without_a_bookmark(qapp, tmp_path, monkeypatch):
    controller = make_controller(tmp_path / "profile", qapp)
    config = controller.config
    parent = tmp_path / "作品"
    child = parent / "子フォルダー"
    child.mkdir(parents=True)
    config.apply({"last_browser_path": str(parent), "browser_sidebar_visible": False})
    preset = save_filter_preset(config, "暖色", replace(ORIGINAL, temperature=25))
    edits = []

    def edit_rule(dialog):
        combo = dialog.findChild(QComboBox)
        recursive = dialog.findChild(QCheckBox)
        edits.append((combo.currentData(), recursive.isChecked()))
        value = (preset, FOLDER_FILTER_DISABLED, None, None)[len(edits) - 1]
        combo.setCurrentIndex(combo.findData(value))
        recursive.setChecked(value is not None)
        return QDialog.DialogCode.Accepted

    monkeypatch.setattr(QDialog, "exec", edit_rule)
    try:
        browser = controller.create_browser_window()
        menu = next(action.menu() for action in browser.menuBar().actions() if action.text() == tr("お気に入り"))
        add_action, filter_action = menu.actions()[:2]
        assert add_action.text() == tr("現在のフォルダを追加")
        assert filter_action.text() == tr("現在のフォルダの画像フィルター…")
        assert browser.current_path is None and not filter_action.isEnabled()
        filter_action.trigger()
        assert not edits

        controller.show_browser_window()
        assert browser.wait_for_scan()
        assert browser.current_path == parent and filter_action.isEnabled()
        assert not browser.sidebar.isVisible()
        child_row = browser.item_model.row_for_path(str(child))
        assert child_row >= 0
        browser.list_view.setCurrentIndex(browser.item_model.index(child_row, 0))
        filter_action.trigger()
        assert edits == [(None, False)]
        group_id = browser.folder_bookmark_model.group_id
        assert controller.metadata_store.list_group_favorites(group_id) == []
        assert folder_filter_for(new_config(config.path.parent), parent) == preset
        assert folder_filter_for(config, child) == preset

        assert browser.navigate_to(child)
        assert browser.wait_for_scan()
        assert browser.current_path == child
        filter_action.trigger()
        assert edits[-1] == (None, False)
        reloaded = new_config(config.path.parent)
        assert folder_filter_for(reloaded, parent) == preset
        assert folder_filter_for(reloaded, child) is None
        filter_action.trigger()
        assert edits[-1] == (FOLDER_FILTER_DISABLED, True)
        assert folder_filter_for(new_config(config.path.parent), child) == preset
        assert controller.metadata_store.list_group_favorites(group_id) == []

        class FilterTestMenu(QMenu):
            def exec(self, *_args):
                return next(action for action in self.actions() if action.text() == tr("フォルダーの画像フィルター…"))

        monkeypatch.setattr(browser_window, "QMenu", FilterTestMenu)
        browser.add_browser_bookmark(parent, item_type="folder")
        browser.set_sidebar_visible(True)
        qapp.processEvents()
        item = browser.folder_bookmark_model.index(0, 0)
        position = browser.favorite_view.visualRect(item).center()
        assert browser.favorite_view.indexAt(position) == item
        browser._show_folder_bookmark_context_menu(position)
        assert edits[-1] == (preset, True)
        assert folder_filter_for(new_config(config.path.parent), parent) is None
    finally:
        close_controller(controller, qapp)


@pytest.fixture
def filter_book(qapp, tmp_path):
    archive = tmp_path / "日本語.cbz"
    with ZipFile(archive, "w") as zip_file:
        for index in range(3):
            payload = BytesIO()
            with Image.new("RGB", (640, 960), (100 + index * 20, 85, 135)) as image:
                image.save(payload, format="PNG")
            zip_file.writestr(f"{index:02}.png", payload.getvalue())
    controller = make_controller(tmp_path / "profile", qapp)
    controller.config.apply({
        "view_mode": "single", "fit_mode": "fit_window", "single_first_page": False,
    })
    window = controller.open_path(archive)
    window.resize(780, 620)
    window.activateWindow()
    window.viewer.setFocus()
    finish_viewer_open(qapp, window)
    assert wait_until(qapp, lambda: window.viewer.displayed_page_indexes == (0,))
    try:
        yield window
    finally:
        close_controller(controller, qapp)


def test_qt_filter_shortcuts_coexist_with_the_single_keys_and_slideshow(filter_book, qapp, monkeypatch):
    window = filter_book
    values = replace(ORIGINAL, temperature=30)
    preset = save_filter_preset(window.config, "昼", values)
    assign_filter_slot(window.config, 4, preset)
    commands = []
    monkeypatch.setattr(window, "dispatch_command", lambda command, *a, **k: commands.append(command))
    slideshow = []
    monkeypatch.setattr(window, "start_slideshow", slideshow.append)
    canvas = window.viewer

    def chord(first, second):
        QTest.keyPress(canvas, first)
        QTest.keyPress(canvas, second)
        QTest.keyRelease(canvas, first)
        QTest.keyRelease(canvas, second)

    for f_first in (False, True):
        digit, f = Qt.Key.Key_4, Qt.Key.Key_F
        chord(f, digit) if f_first else chord(digit, f)
        assert window.image_filter_state.values == values
        assert "昼" in window.status.currentMessage()
        digit = Qt.Key.Key_0
        chord(f, digit) if f_first else chord(digit, f)
        assert window.image_filter_state.values == ORIGINAL
    assert commands == []
    chord(Qt.Key.Key_2, Qt.Key.Key_S)
    chord(Qt.Key.Key_S, Qt.Key.Key_3)
    assert slideshow == [2, 3]
    QTest.keyClick(canvas, Qt.Key.Key_F)
    QTest.keyClick(canvas, Qt.Key.Key_0)
    assert len(commands) == 2

    editor = QLineEdit(canvas)
    editor.show()
    editor.setFocus()
    qapp.processEvents()
    QTest.keyClicks(editor, "F04")
    assert editor.text() == "F04"
    assert len(commands) == 2
    assert window.image_filter_state.values == ORIGINAL


@pytest.mark.parametrize(("text", "key"), [
    ("F", Qt.Key.Key_F), ("0", Qt.Key.Key_0), ("4", Qt.Key.Key_4),
])
def test_held_shortcut_runs_reassigned_navigation_on_release(filter_book, text, key):
    window = filter_book
    window.config.apply({
        "viewer_slideshow_chord_enabled": False,
        "shortcut_bindings": {"viewer": {
            "viewer_toggle_fullscreen": ["F11"],
            "viewer_fit_window": ["W"],
            "viewer_next_page": [text],
        }},
    })
    QTest.keyPress(window.viewer, key)
    assert window.model.current_index == 0
    QTest.keyRelease(window.viewer, key)
    assert window.model.current_index == 1


def test_reassigned_actions_and_commands_yield_to_filter_chords(filter_book, monkeypatch):
    window = filter_book
    window.config.apply({"shortcut_bindings": {"viewer": {
        "viewer_toggle_fullscreen": ["F11"],
        "viewer_fit_window": ["W"],
        "viewer_copy_view": ["F"],
        "viewer_zoom_out": ["0"],
    }}})
    commands = []
    monkeypatch.setattr(window, "dispatch_command", lambda command: commands.append(command))
    copied = []
    window.viewer_copy_view_action.triggered.disconnect(window.copy_current_view)
    window.viewer_copy_view_action.triggered.connect(lambda: copied.append(True))
    preset = save_filter_preset(window.config, "昼", replace(ORIGINAL, brightness=120))
    assign_filter_slot(window.config, 4, preset)
    canvas = window.viewer
    for first, second, expected in (
        (Qt.Key.Key_F, Qt.Key.Key_4, preset), (Qt.Key.Key_0, Qt.Key.Key_F, None),
        (Qt.Key.Key_4, Qt.Key.Key_F, preset), (Qt.Key.Key_F, Qt.Key.Key_0, None),
    ):
        QTest.keyPress(canvas, first)
        QTest.keyPress(canvas, second)
        QTest.keyRelease(canvas, second)
        QTest.keyRelease(canvas, first)
        assert window.image_filter_state.preset_id == expected
    assert not copied and not commands
    QTest.keyClick(canvas, Qt.Key.Key_F)
    assert copied == [True]
    QTest.keyClick(canvas, Qt.Key.Key_0)
    assert len(commands) == 1
    QTest.keyClick(canvas, Qt.Key.Key_F11)
    QTest.keyClick(canvas, Qt.Key.Key_W)
    assert commands[-2:] == [TOGGLE_FULLSCREEN, FIT_WINDOW]


def test_explicit_off_and_inheritance_on_reopened_profile(qapp, tmp_path, monkeypatch):
    profile = tmp_path / "profile"
    config = new_config(profile)
    parent = tmp_path / "親"
    off = parent / "対象"
    sibling = parent / "別"
    for folder in (off, sibling):
        folder.mkdir(parents=True)
    with Image.new("RGB", (80, 120), "gray") as image:
        image.save(parent / "親画像.png")
        image.save(off / "子画像.png")
        payload = BytesIO()
        image.save(payload, format="PNG")
    archive = sibling / "本.cbz"
    with ZipFile(archive, "w") as book:
        book.writestr("01.png", payload.getvalue())
    preset = save_filter_preset(config, "親の色", replace(ORIGINAL, temperature=30))
    assign_folder_filter(config, parent, preset, recursive=True)

    def edit(profile_config, label):
        def select(dialog):
            choices = dialog.findChild(QComboBox)
            index = choices.findText(tr(label))
            assert index >= 0
            choices.setCurrentIndex(index)
            return QDialog.DialogCode.Accepted

        monkeypatch.setattr(QDialog, "exec", select)
        from app.viewer_filter_panel import edit_favorite_folder_filter
        edit_favorite_folder_filter(None, profile_config, off)

    edit(config, "自動適用しない")
    controller = make_controller(profile, qapp)
    try:
        window = controller.open_path(off / "子画像.png")
        finish_viewer_open(qapp, window)
        assert window.image_filter_state.preset_id is None
        for path in (parent / "親画像.png", archive):
            assert window.open_path(path)
            finish_viewer_open(qapp, window)
            assert window.image_filter_state.preset_id == preset
        edit(controller.config, "親の設定を引き継ぐ")
        assert window.open_path(off / "子画像.png")
        finish_viewer_open(qapp, window)
        assert window.image_filter_state.preset_id == preset
    finally:
        close_controller(controller, qapp)


def test_favorite_editor_and_group_delete_clear_only_last_membership(qapp, tmp_path):
    controller = make_controller(tmp_path / "profile", qapp)
    config = controller.config
    config.set("last_browser_path", str(tmp_path))
    parent = tmp_path / "作品"
    child = parent / "子"
    other = parent / "別"
    child.mkdir(parents=True)
    other.mkdir()
    base = save_filter_preset(config, "親", replace(ORIGINAL, temperature=30))
    custom = save_filter_preset(config, "子", replace(ORIGINAL, gamma=130))
    assign_folder_filter(config, parent, base, recursive=True)
    assign_folder_filter(config, child, custom)
    assign_folder_filter(config, other, custom)

    try:
        browser = controller.show_browser_window()
        tabs = browser.favorite_tabs
        store = tabs.store
        group = store.create_favorite_group("もう一つ")
        store.add_group_favorite(1, str(child))
        store.add_group_favorite(group, str(child))
        store.add_group_favorite(1, str(other))
        editor = SimpleNamespace(
            favorite_rows=lambda: [{"path": str(other), "label": "", "color": ""}],
            separators=lambda: [],
            color_display=lambda: {
                "icon": True, "left_bar": True, "background": False,
                "text": False, "background_transparency": 68,
            },
        )
        browser._save_favorite_editor(editor, 1)
        assert folder_filter_for(config, child) == custom
        tabs.reload(group)
        index = next(i for i in range(tabs.count()) if tabs.tabBar().tabData(i) == group)
        tabs.delete_group(index)
        assert folder_filter_for(config, child) == base
        assert folder_filter_for(config, other) == custom
        assert custom in filter_presets(config)
        assert folder_filter_for(new_config(tmp_path / "profile"), child) == base
    finally:
        close_controller(controller, qapp)


def test_panel_edits_visible_pixels_and_loupe_without_reloading(filter_book, qapp, monkeypatch):
    window = filter_book
    canvas = window.viewer
    window.image_filter_dock.show()
    qapp.processEvents()

    def pixel():
        painted = canvas.grab().toImage()
        return painted.pixelColor(painted.width() // 2, painted.height() // 2).red()

    # Opening the dock resizes the viewport and schedules its own render.
    assert wait_until(qapp, lambda: pixel() == 100 and not window._raster_viewport_timer.isActive())
    calls = []
    refresh = window._refresh_view

    def observe_refresh(*args, **kwargs):
        calls.append(sys._getframe(1).f_code.co_name)
        return refresh(*args, **kwargs)

    monkeypatch.setattr(window, "_refresh_view", observe_refresh)
    slider, readout = window.image_filter_panel.sliders["brightness"]
    for value in (180, 65, 145, 50):
        slider.setValue(value)
    assert readout.text() == "0.50"
    assert wait_until(qapp, lambda: pixel() == 50)
    assert calls == []
    original_button = next(
        button for button in window.image_filter_panel.findChildren(QPushButton)
        if button.text() == tr("元画像")
    )
    QTest.mousePress(original_button, Qt.MouseButton.LeftButton)
    assert pixel() == 100
    QTest.mouseRelease(original_button, Qt.MouseButton.LeftButton)
    assert wait_until(qapp, lambda: pixel() == 50)
    assert canvas.toggle_magnifier(canvas._last_image_layout[0][0].center())
    assert wait_until(
        qapp, lambda: canvas.magnifier_active and not canvas._magnifier_waiting_for_pdf and pixel() == 50,
    )
    # Opening the loupe may promote the source resolution once. Measure slider
    # changes after that independent work settles.
    calls.clear()
    slider.setValue(140)
    assert wait_until(qapp, lambda: pixel() == 140)
    assert canvas.magnifier_active
    assert calls == []

    monkeypatch.setattr(QInputDialog, "getText", lambda *a, **kw: ("ルーペ", True))
    window.image_filter_panel._save(False)
    preset = window.image_filter_state.preset_id
    assert filter_presets(window.config)[preset].values.brightness == 140
    slider.setValue(125)
    monkeypatch.setattr(QInputDialog, "getText", lambda *a, **kw: ("ルーペ編集", True))
    window.image_filter_panel._save(True)
    assert filter_presets(window.config)[preset].values.brightness == 125
    assert filter_presets(window.config)[preset].name == "ルーペ編集"
    window._apply_image_filter_slot(0)
    assert pixel() == 100


def test_filter_reset_buttons_restore_pixels_without_writing_the_preset(filter_book, qapp, tmp_path):
    window = filter_book
    panel = window.image_filter_panel
    window.image_filter_dock.show()
    qapp.processEvents()

    def pixel():
        painted = window.viewer.grab().toImage()
        return painted.pixelColor(painted.width() // 2, painted.height() // 2)

    def click_button(**criteria):
        button = next(
            button for button in panel.findChildren(QPushButton)
            if all(getattr(button, name)() == value for name, value in criteria.items())
        )
        QTest.mouseClick(button, Qt.MouseButton.LeftButton)

    assert wait_until(qapp, lambda: pixel().red() == 100 and not window._raster_viewport_timer.isActive())
    original_pixel = pixel()
    saved_values = ImageFilter(brightness=50)
    preset_id = save_filter_preset(window.config, "Saved", saved_values)
    assign_filter_slot(window.config, 5, preset_id)
    assign_folder_filter(window.config, tmp_path, preset_id, recursive=True)
    window._apply_image_filter_slot(5)
    assert wait_until(qapp, lambda: pixel().red() == 50)

    edits = ImageFilter(brightness=134, saturation=63, contrast=120, gamma=140,
                        black=10, white=235, temperature=25)
    for field, (slider, readout) in panel.sliders.items():
        slider.setValue(getattr(edits, field))
        before = panel.state.values
        default = FILTER_LIMITS[field][2]
        click_button(accessibleName=tr("{p0}をリセット", p0=slider.accessibleName()))
        assert panel.state.values == before.with_value(field, default)
        assert slider.value() == default
        assert readout.text() == ("1.00" if default == 100 else str(default))
        if field == "brightness":
            assert wait_until(qapp, lambda: pixel() == original_pixel)
        slider.setValue(getattr(edits, field))

    assert panel.state.values == edits
    assert wait_until(qapp, lambda: pixel() != original_pixel)
    click_button(text=tr("すべてリセット"))
    assert panel.state.values == ORIGINAL
    assert panel.presets.currentData() == panel.state.preset_id == preset_id
    assert all(slider.value() == getattr(ORIGINAL, field) for field, (slider, _) in panel.sliders.items())
    assert wait_until(qapp, lambda: pixel() == original_pixel)

    click_button(text=tr("補正を解除"))
    assert panel.state.preset_id is None
    saved = new_config(window.config.path.parent)
    assert filter_presets(saved)[preset_id].values == saved_values
    assert filter_slots(saved)["5"] == preset_id
    assert folder_filter_for(saved, tmp_path / "child") == preset_id


def test_actual_archive_and_folder_open_apply_automatic_rules(filter_book, qapp, tmp_path):
    window = filter_book
    folder = tmp_path / "子フォルダー"
    folder.mkdir()
    photo = folder / "画像.png"
    Image.new("RGB", (240, 360), (80, 80, 80)).save(photo)
    preset = save_filter_preset(window.config, "自動", replace(ORIGINAL, brightness=85))
    assign_folder_filter(window.config, tmp_path, preset, recursive=True)
    assert window.open_path(photo)
    finish_viewer_open(qapp, window)
    assert window.image_filter_state.preset_id == preset
    window._apply_image_filter_slot(0)
    assert window.image_filter_state.values == ORIGINAL
    assert window.open_path(tmp_path / "日本語.cbz")
    finish_viewer_open(qapp, window)
    assert window.image_filter_state.preset_id == preset


@pytest.mark.parametrize("scope", ["book", "application"])
def test_manual_filter_survives_page_turning(filter_book, qapp, scope):
    window = filter_book
    canvas = window.viewer
    window.config.apply({SCOPE: scope}, save=True)
    preset = save_filter_preset(window.config, "閲覧用", replace(ORIGINAL, brightness=50))
    window._apply_image_filter_preset(preset)

    def red_pixel():
        painted = canvas.grab().toImage()
        return painted.pixelColor(painted.width() // 2, painted.height() // 2).red()

    assert wait_until(qapp, lambda: red_pixel() == 50)
    window.next_page()
    assert wait_until(qapp, lambda: canvas.displayed_page_indexes == (1,) and red_pixel() == 60)
    assert window.image_filter_state.preset_id == preset


def test_pixel_levels_saturation_gamma_and_temperature_keep_alpha_and_dpr(qapp):
    source = QImage(32, 32, QImage.Format.Format_RGBA8888)
    source.fill(QColor(100, 70, 120, 128))
    source.setDevicePixelRatio(1.5)
    converted = filter_qimage(
        source, ImageFilter(saturation=0, black=15, white=225, gamma=160, temperature=30),
        Event(),
    )
    color = converted.pixelColor(10, 10)
    assert color.red() > color.green() > color.blue()
    assert color.alpha() == 128
    assert converted.devicePixelRatio() == 1.5
    assert source.pixelColor(10, 10).getRgb() == (100, 70, 120, 128)
    assert ImageFilter(white=20).with_value("black", 24).black == 19
    assert ImageFilter(black=20).with_value("white", 10).white == 21


def test_inflight_projection_cannot_overwrite_new_page_and_filter(qapp, monkeypatch):
    widget = QWidget()
    pool = QThreadPool(widget)
    pool.setMaxThreadCount(1)
    projection = ViewerFilterProjection(widget, pool)
    started, unblock = Event(), Event()
    filter_calls = []

    def delayed(source, values, cancelled):
        filter_calls.append(values.brightness)
        if values.brightness == 50:
            started.set()
            assert unblock.wait(3)
        # Simulate a native operation that completed after cancellation.
        return filter_qimage(source, values, Event())

    monkeypatch.setattr(viewer_filter_render, "filter_qimage", delayed)
    first = QImage(32, 32, QImage.Format.Format_RGB32)
    first.fill(QColor(70, 80, 100))
    second = QImage(first)
    second.fill(QColor(100, 80, 70))

    def paint(role, source):
        projection.begin_paint(magnifier=False)
        result = projection.select(role, source)
        projection.finish_paint()
        return result

    try:
        projection.set_values(replace(ORIGINAL, brightness=50))
        assert paint("old-page", first) is None
        assert started.wait(2)
        for brightness in (20, 60, 150):
            projection.set_values(replace(ORIGINAL, brightness=brightness))
            assert paint("new-page", second) is None
        unblock.set()
        assert wait_until(qapp, lambda: paint("new-page", second) is not None)
        assert paint("new-page", second).pixelColor(0, 0).red() == 150
        assert filter_calls == [50, 150]
        assert "old-page" not in projection._results
    finally:
        unblock.set()
        projection.close()
        assert pool.waitForDone(3000)
