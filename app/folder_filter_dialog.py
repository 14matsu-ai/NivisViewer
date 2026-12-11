from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QItemSelectionModel, Qt
from PySide6.QtWidgets import (
    QAbstractItemView, QComboBox, QDialog, QDialogButtonBox, QFileDialog,
    QFormLayout, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QMessageBox,
    QPushButton, QTreeWidget, QTreeWidgetItem, QVBoxLayout,
)

from .i18n import tr
from .viewer_image_filters import (
    FOLDER_FILTER_DISABLED, filter_path_key, filter_presets, folder_assignments,
    folder_filter_rule,
)


_FOLDER_ONLY = "このフォルダのみ"
_INCLUDE_SUBFOLDERS = "サブフォルダーを含める"
_MISSING_PRESET = "見つからないプリセット"


def _preset_id(rule: dict) -> str | None:
    if rule.get("disabled") is True:
        return FOLDER_FILTER_DISABLED
    value = rule.get("preset")
    return value if isinstance(value, str) and value else None


class _FolderFilterRuleDialog(QDialog):
    def __init__(self, parent, *, path, preset_id=None, recursive=False, adding=False, bulk=False):
        super().__init__(parent)
        self.setWindowTitle(tr("割り当てを一括変更" if bulk else "フォルダーの画像フィルター"))
        self.adding = adding
        layout = QFormLayout(self)
        if not bulk:
            self.path_edit = QLineEdit(path, self)
            self.path_edit.setReadOnly(not adding)
        if adding:
            path_row = QHBoxLayout()
            path_row.addWidget(self.path_edit, 1)
            browse = QPushButton(tr("参照…"), self)
            browse.clicked.connect(self._browse)
            path_row.addWidget(browse)
            layout.addRow(tr("対象フォルダ:"), path_row)
        elif not bulk:
            layout.addRow(tr("対象フォルダ:"), self.path_edit)

        self.preset_combo = QComboBox(self)
        self.preset_combo.setPlaceholderText(tr("未選択"))
        self.preset_combo.addItem(tr("自動適用しない"), FOLDER_FILTER_DISABLED)
        for key, preset in parent.presets.items():
            self.preset_combo.addItem(preset.name, key)
        if preset_id is not None and self.preset_combo.findData(preset_id) < 0:
            self.preset_combo.addItem(tr(_MISSING_PRESET), preset_id)
        self.preset_combo.setCurrentIndex(self.preset_combo.findData(preset_id))
        layout.addRow(tr("プリセット"), self.preset_combo)

        self.scope_combo = QComboBox(self)
        if bulk:
            self.scope_combo.addItem(tr("フォルダごとの適用範囲を保持"), None)
        self.scope_combo.addItem(tr(_FOLDER_ONLY), False)
        self.scope_combo.addItem(tr(_INCLUDE_SUBFOLDERS), True)
        self.scope_combo.setCurrentIndex(0 if bulk else int(recursive))
        layout.addRow(tr("適用範囲:"), self.scope_combo)

        self.buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel, self,
        )
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        layout.addRow(self.buttons)
        self.preset_combo.currentIndexChanged.connect(self._sync_ok)
        self._sync_ok()
        self.resize(510, self.sizeHint().height())

    def _sync_ok(self):
        ok_button = self.buttons.button(QDialogButtonBox.StandardButton.Ok)
        ok_button.setEnabled(self.preset_combo.currentIndex() >= 0)

    def _browse(self):
        path = QFileDialog.getExistingDirectory(self, tr("対象フォルダを選択"), self.path_edit.text())
        if path:
            self.path_edit.setText(path)

    def accept(self):
        if self.preset_combo.currentIndex() < 0:
            return
        if self.adding:
            path = self.path_edit.text()
            if "\0" in path or not Path(path).is_absolute():
                QMessageBox.warning(self, self.windowTitle(), tr("対象フォルダを絶対パスで指定してください。"))
                return
            if filter_path_key(path) in self.parent().rules:
                QMessageBox.warning(self, self.windowTitle(), tr("このフォルダには既に画像フィルターの指定があります。"))
                return
        super().accept()


class FolderFilterDialog(QDialog):
    def __init__(self, config, current_path: Path | None, parent=None):
        super().__init__(parent)
        self.setWindowTitle(tr("フォルダ別画像フィルターの管理"))
        self.resize(780, 460)
        self.current_path = str(current_path) if current_path is not None else ""
        self.presets = filter_presets(config)
        self.original_rules = folder_assignments(config)
        self.rules = self.original_rules.copy()

        layout = QVBoxLayout(self)
        self.list = QTreeWidget(self)
        self.list.setHeaderLabels([tr("対象フォルダ"), tr("プリセット"), tr("適用範囲")])
        self.list.setRootIsDecorated(False)
        self.list.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.list.header().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for column in (1, 2):
            self.list.header().setSectionResizeMode(column, QHeaderView.ResizeMode.ResizeToContents)
        for path, rule in self.rules.items():
            if isinstance(rule, dict) and _preset_id(rule) is not None:
                self._append(path, rule)
        self.list.setSortingEnabled(True)
        self.list.sortItems(0, Qt.SortOrder.AscendingOrder)
        self.list.itemDoubleClicked.connect(lambda *_: self._edit_selected())
        layout.addWidget(self.list, 1)

        actions = QHBoxLayout()
        self.add_button = QPushButton(tr("割り当てを追加…"), self)
        self.add_button.clicked.connect(self._add)
        self.edit_button = QPushButton(tr("編集…"), self)
        self.edit_button.clicked.connect(self._edit_selected)
        self.bulk_button = QPushButton(tr("割り当てを一括変更…"), self)
        self.bulk_button.clicked.connect(self._edit_multiple)
        self.remove_button = QPushButton(tr("割り当てを削除"), self)
        self.remove_button.setToolTip(tr("個別の指定を消して親フォルダの設定を引き継ぎます。"))
        self.remove_button.clicked.connect(self._remove_selected)
        for button in (self.add_button, self.edit_button, self.bulk_button, self.remove_button):
            actions.addWidget(button)
        actions.addStretch(1)
        layout.addLayout(actions)
        self.list.itemSelectionChanged.connect(self._sync_actions)
        self._sync_actions()

        self.buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel, self,
        )
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        layout.addWidget(self.buttons)

    def changes(self):
        return {
            path: self.rules.get(path)
            for path in self.rules.keys() | self.original_rules.keys()
            if self.rules.get(path) != self.original_rules.get(path)
        }

    def _sync_actions(self):
        count = len(self.list.selectedItems())
        self.edit_button.setEnabled(count == 1)
        self.bulk_button.setEnabled(count > 1)
        self.remove_button.setEnabled(count > 0)

    def _append(self, path, rule):
        item = QTreeWidgetItem(self.list, [path])
        item.setToolTip(0, path)
        self._set_item_rule(item, rule)
        return item

    def _set_item_rule(self, item, rule):
        preset_id = _preset_id(rule)
        preset = self.presets.get(preset_id)
        if preset_id == FOLDER_FILTER_DISABLED:
            label = tr("自動適用しない")
        elif preset is not None:
            label = preset.name
        else:
            label = tr(_MISSING_PRESET)
        item.setText(1, label)
        item.setToolTip(1, preset_id if preset is None and preset_id != FOLDER_FILTER_DISABLED else label)
        item.setText(2, tr(_INCLUDE_SUBFOLDERS if rule.get("recursive") is True else _FOLDER_ONLY))

    def _add(self):
        dialog = _FolderFilterRuleDialog(self, path=self.current_path, adding=True)
        try:
            if dialog.exec() == QDialog.DialogCode.Accepted:
                path = filter_path_key(dialog.path_edit.text())
                rule = folder_filter_rule(
                    dialog.preset_combo.currentData(), recursive=dialog.scope_combo.currentData(),
                )
                self.rules[path] = rule
                item = self._append(path, rule)
                self.list.setCurrentItem(item, 0, QItemSelectionModel.SelectionFlag.ClearAndSelect)
        finally:
            dialog.deleteLater()

    def _edit_selected(self):
        items = self.list.selectedItems()
        if len(items) == 1:
            path = items[0].text(0)
            rule = self.rules[path]
            self._edit(items, path=path, preset_id=_preset_id(rule), recursive=rule.get("recursive") is True)

    def _edit_multiple(self):
        items = self.list.selectedItems()
        if len(items) > 1:
            ids = {_preset_id(self.rules[item.text(0)]) for item in items}
            preset_id = next(iter(ids)) if len(ids) == 1 else None
            self._edit(items, path="", preset_id=preset_id, bulk=True)

    def _edit(self, items, **kwargs):
        dialog = _FolderFilterRuleDialog(self, **kwargs)
        try:
            if dialog.exec() != QDialog.DialogCode.Accepted:
                return
            preset_id = dialog.preset_combo.currentData()
            scope = dialog.scope_combo.currentData()
            for item in items:
                path = item.text(0)
                recursive = self.rules[path].get("recursive") is True if scope is None else scope
                rule = folder_filter_rule(preset_id, recursive=recursive)
                self.rules[path] = rule
                self._set_item_rule(item, rule)
        finally:
            dialog.deleteLater()

    def _remove_selected(self):
        for item in self.list.selectedItems():
            self.rules.pop(item.text(0))
            self.list.takeTopLevelItem(self.list.indexOfTopLevelItem(item))
