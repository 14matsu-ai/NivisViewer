from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFileDialog, QMessageBox

from app.config_manager import ConfigManager
from app.folder_filter_dialog import FolderFilterDialog, _FolderFilterRuleDialog
from app.i18n import tr
from app.viewer_image_filters import (
    FOLDER_FILTER_DISABLED, FOLDERS, ImageFilter, assign_folder_filter,
    filter_path_key, filter_presets, folder_assignments, folder_filter_for, save_filter_preset,
)
from tests.test_application_controller import close_controller, make_controller


def click(widget):
    QTest.mouseClick(widget, Qt.MouseButton.LeftButton)


def find_row(dialog, path):
    key = filter_path_key(path)
    return next(item for item in dialog.list.findItems(key, Qt.MatchFlag.MatchExactly))


def click_row(dialog, path, modifiers=Qt.KeyboardModifier.NoModifier):
    item = find_row(dialog, path)
    dialog.list.scrollToItem(item)
    QTest.mouseClick(dialog.list.viewport(), Qt.MouseButton.LeftButton, modifiers,
                     dialog.list.visualItemRect(item).center())


def favorites_actions(browser):
    menu = next(action.menu() for action in browser.menuBar().actions() if action.text() == tr("お気に入り"))
    return {action.text(): action for action in menu.actions()}


def test_manage_folder_filters_from_menu_with_batch_selection_and_shared_rules(qapp, tmp_path, monkeypatch):
    controller = make_controller(tmp_path / "profile", qapp)
    config = controller.config
    root = tmp_path / "作品"
    child = root / "子"
    child.mkdir(parents=True)
    offline_a = tmp_path / "a-未接続"
    offline_b = tmp_path / "b-未接続"
    offline_c = tmp_path / "c-未接続"
    unselected = tmp_path / "z-未接続"
    updated_elsewhere = tmp_path / "変更中に追加"
    added = tmp_path / "新規フォルダ"
    config.apply({"last_browser_path": str(child), "browser_sidebar_visible": False})
    warm = save_filter_preset(config, "暖色", ImageFilter(temperature=20))
    cool = save_filter_preset(config, "寒色", ImageFilter(temperature=-20))
    assign_folder_filter(config, root, warm, recursive=True)
    assign_folder_filter(config, offline_a, warm)
    assign_folder_filter(config, offline_b, cool, recursive=True)
    assign_folder_filter(config, offline_c, cool)
    unselected_rule = {"preset": "old-missing-id", "recursive": True, "extra": "keep"}
    config.apply({FOLDERS: {**folder_assignments(config), filter_path_key(unselected): unselected_rule}})

    def single_folder_exec(dialog):
        choice, expected = single_choices.pop(0)
        combo = dialog.findChild(QComboBox)
        assert combo.currentData() == expected
        combo.setCurrentIndex(combo.findData(choice))
        dialog.findChild(QCheckBox).setChecked(choice is not None)
        return QDialog.DialogCode.Accepted

    def rule_exec(dialog):
        dialog.show()
        qapp.processEvents()
        mode, preset, scope = rule_edits.pop(0)
        if mode == "add":
            assert dialog.path_edit.text() == str(child)
            assert not dialog.path_edit.isReadOnly()
            # Enter a normalized path without requiring the folder to be available.
            dialog.path_edit.setText(str(added / ".." / added.name))
        elif mode == "edit":
            assert dialog.path_edit.isReadOnly()
            assert dialog.preset_combo.currentData() == cool
        else:
            assert dialog.scope_combo.currentData() is None
        dialog.preset_combo.setCurrentIndex(dialog.preset_combo.findData(preset))
        if scope is not None:
            dialog.scope_combo.setCurrentIndex(dialog.scope_combo.findData(scope))
        click(dialog.buttons.button(QDialogButtonBox.StandardButton.Ok))
        return dialog.result()

    def manager_exec(dialog):
        dialog.show()
        qapp.processEvents()
        assert find_row(dialog, offline_a).text(1) == "暖色"
        assert find_row(dialog, offline_b).text(2) == tr("サブフォルダーを含める")
        assert find_row(dialog, child).text(1) == tr("自動適用しない")
        assert find_row(dialog, unselected).text(1) == tr("見つからないプリセット")

        click(dialog.add_button)
        assert find_row(dialog, added).text(1) == "寒色"
        click(dialog.edit_button)
        assert find_row(dialog, added).text(1) == "暖色"
        assert find_row(dialog, added).text(2) == tr("サブフォルダーを含める")

        click_row(dialog, offline_a)
        click_row(dialog, offline_b, Qt.KeyboardModifier.ControlModifier)
        assert len(dialog.list.selectedItems()) == 2
        assert not dialog.edit_button.isEnabled()
        click(dialog.bulk_button)
        assert find_row(dialog, offline_a).text(1) == find_row(dialog, offline_b).text(1) == "寒色"
        assert find_row(dialog, offline_a).text(2) == tr("このフォルダのみ")
        assert find_row(dialog, offline_b).text(2) == tr("サブフォルダーを含める")

        click_row(dialog, offline_b)
        click_row(dialog, offline_c, Qt.KeyboardModifier.ShiftModifier)
        assert {item.text(0) for item in dialog.list.selectedItems()} == {
            filter_path_key(offline_b), filter_path_key(offline_c),
        }
        click(dialog.bulk_button)
        assert find_row(dialog, offline_c).text(1) == tr("自動適用しない")
        assert find_row(dialog, offline_c).text(2) == tr("サブフォルダーを含める")

        click_row(dialog, child)
        click(dialog.remove_button)
        assert folder_filter_for(config, child) is None  # The draft has not been saved.
        assign_folder_filter(config, updated_elsewhere, cool)
        click(dialog.buttons.button(QDialogButtonBox.StandardButton.Ok))
        return dialog.result()

    single_choices = [(FOLDER_FILTER_DISABLED, None), (cool, None)]
    rule_edits = [("add", cool, False), ("edit", warm, True),
                  ("bulk", cool, None), ("bulk", FOLDER_FILTER_DISABLED, True)]
    try:
        browser = controller.show_browser_window()
        assert browser.wait_for_scan() and browser.current_path == child
        actions = favorites_actions(browser)
        current = actions[tr("現在のフォルダの画像フィルター…")]
        manage = actions[tr("フォルダ別画像フィルターの管理…")]
        monkeypatch.setattr(QDialog, "exec", single_folder_exec)
        current.trigger()
        monkeypatch.setattr(_FolderFilterRuleDialog, "exec", rule_exec)
        monkeypatch.setattr(FolderFilterDialog, "exec", manager_exec)
        manage.trigger()
        assert not rule_edits
        reloaded = ConfigManager(config.path)
        reloaded.load()
        assert folder_filter_for(reloaded, child) == warm
        assert folder_filter_for(reloaded, offline_a) == cool
        assert folder_filter_for(reloaded, offline_a / "孫") is None
        assert folder_filter_for(reloaded, offline_c / "孫") is None
        assert folder_assignments(reloaded)[filter_path_key(offline_b)] == {"disabled": True, "recursive": True}
        assert folder_filter_for(reloaded, added / "孫") == warm
        assert folder_assignments(reloaded)[filter_path_key(unselected)] == unselected_rule
        assert folder_filter_for(reloaded, updated_elsewhere) == cool
        assert set(filter_presets(reloaded)) == {warm, cool}
        assert controller.metadata_store.list_group_favorites(browser.folder_bookmark_model.group_id) == []
        current.trigger()
        assert not single_choices
        assert folder_filter_for(config, child) == cool
    finally:
        close_controller(controller, qapp)


def test_manager_cancel_discards_changes_and_rejects_duplicate_paths(qapp, tmp_path, monkeypatch):
    config = ConfigManager(tmp_path / "config.json")
    config.load()
    folder = tmp_path / "元の割り当て"
    preset = save_filter_preset(config, "読書", ImageFilter(brightness=110))
    assign_folder_filter(config, folder, preset)
    before = config.path.read_bytes()
    warnings = []
    monkeypatch.setattr(QMessageBox, "warning", lambda _dialog, _title, text: warnings.append(text))
    monkeypatch.setattr(QFileDialog, "getExistingDirectory", lambda *_args: str(folder))
    controller = make_controller(tmp_path, qapp)

    def duplicate_exec(dialog):
        dialog.show()
        qapp.processEvents()
        dialog._browse()
        dialog.preset_combo.setCurrentIndex(dialog.preset_combo.findData(preset))
        click(dialog.buttons.button(QDialogButtonBox.StandardButton.Ok))
        assert dialog.isVisible()
        dialog.reject()
        return dialog.result()

    def cancel_exec(dialog):
        dialog.show()
        qapp.processEvents()
        click(dialog.add_button)
        click_row(dialog, folder)
        click(dialog.remove_button)
        assert dialog.list.topLevelItemCount() == 0
        click(dialog.buttons.button(QDialogButtonBox.StandardButton.Cancel))
        return dialog.result()

    monkeypatch.setattr(_FolderFilterRuleDialog, "exec", duplicate_exec)
    monkeypatch.setattr(FolderFilterDialog, "exec", cancel_exec)
    try:
        browser = controller.create_browser_window()
        assert browser.current_path is None
        favorites_actions(browser)[tr("フォルダ別画像フィルターの管理…")].trigger()
        assert warnings == [tr("このフォルダには既に画像フィルターの指定があります。")]
        assert folder_filter_for(controller.config, folder) == preset
        assert config.path.read_bytes() == before
    finally:
        close_controller(controller, qapp)
