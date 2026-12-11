"""Image-filter controls shared by the Viewer and the favorite-folder menu."""

from PySide6.QtCore import QSignalBlocker, Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QGridLayout,
    QHBoxLayout, QInputDialog, QLabel, QPushButton, QSlider, QVBoxLayout, QWidget,
)

from .i18n import tr
from .viewer_image_filters import (
    FILTER_LIMITS, FOLDER_FILTER_DISABLED, ORIGINAL, SCOPE, assign_filter_slot, assign_folder_filter, filter_path_key,
    filter_presets, filter_slots, folder_assignments, save_filter_preset,
)


class ViewerFilterPanel(QWidget):
    values_changed = Signal(object)
    preset_activated = Signal(str)
    original_held = Signal(bool)
    clear_requested = Signal()

    def __init__(self, config, state, parent=None):
        super().__init__(parent)
        self.config = config
        self.state = state
        self.setMinimumWidth(250)

        outer = QVBoxLayout(self)
        form = QFormLayout()
        self.presets = QComboBox()
        self.presets.activated.connect(self._activate)
        form.addRow(tr("プリセット"), self.presets)
        self.scope = QComboBox()
        self.scope.addItem(tr("この本だけ"), "book")
        self.scope.addItem(tr("アプリ終了まで"), "application")
        self.scope.activated.connect(self._set_scope)
        form.addRow(tr("手動適用の期間"), self.scope)
        outer.addLayout(form)

        save_row = QHBoxLayout()
        save_row.addWidget(self._button(tr("新規登録"), lambda: self._save(False)))
        self.edit_button = self._button(tr("選択中を更新"), lambda: self._save(True))
        save_row.addWidget(self.edit_button)
        outer.addLayout(save_row)

        sliders = QGridLayout()
        sliders.setColumnStretch(1, 1)
        self.sliders = {}
        names = {
            "brightness": tr("明るさ"), "saturation": tr("彩度"),
            "contrast": tr("コントラスト"), "gamma": tr("ガンマ"),
            "black": tr("入力黒点"), "white": tr("入力白点"), "temperature": tr("色温度"),
        }
        for row, (key, (low, high, default)) in enumerate(FILTER_LIMITS.items()):
            slider = QSlider(Qt.Orientation.Horizontal)
            slider.setRange(low, high)
            slider.setAccessibleName(names[key])
            slider.valueChanged.connect(lambda value, k=key: self._change_value(k, value))
            readout = QLabel()
            readout.setMinimumWidth(self.fontMetrics().horizontalAdvance("−100"))
            reset = self._button(tr("リセット"), lambda k=key, n=default: self._change_value(k, n))
            reset.setAccessibleName(tr("{p0}をリセット", p0=names[key]))
            sliders.addWidget(QLabel(names[key]), row, 0)
            sliders.addWidget(slider, row, 1)
            sliders.addWidget(readout, row, 2)
            sliders.addWidget(reset, row, 3)
            self.sliders[key] = slider, readout
        outer.addLayout(sliders)

        slot_row = QHBoxLayout()
        self.slots = QComboBox()
        self.slots.setAccessibleName(tr("数字枠"))
        slot_row.addWidget(self.slots, 1)
        self.assign_button = self._button(tr("割り当て"), lambda: self._assign(True))
        slot_row.addWidget(self.assign_button)
        slot_row.addWidget(self._button(tr("枠を解除"), lambda: self._assign(False)))
        outer.addLayout(slot_row)

        preview_row = QHBoxLayout()
        original = QPushButton(tr("元画像"))
        original.setToolTip(tr("押している間だけ補正前の画像を表示"))
        original.pressed.connect(lambda: self.original_held.emit(True))
        original.released.connect(lambda: self.original_held.emit(False))
        preview_row.addWidget(original)
        preview_row.addWidget(self._button(tr("すべてリセット"), lambda: self.values_changed.emit(ORIGINAL)))
        preview_row.addWidget(self._button(tr("補正を解除"), self.clear_requested.emit))
        outer.addLayout(preview_row)
        outer.addStretch()
        self.sync()

    @staticmethod
    def _button(label, callback):
        button = QPushButton(label)
        button.clicked.connect(lambda _checked: callback())
        return button

    def _activate(self, _index):
        preset_id = self.presets.currentData()
        if preset_id:
            self.preset_activated.emit(preset_id)

    def _set_scope(self, _index):
        self.config.apply({SCOPE: self.scope.currentData()}, save=True)
        self.state.update_scope()

    def _change_value(self, field, value):
        self.values_changed.emit(self.state.values.with_value(field, value))
        self.sync_values()

    def _save(self, edit):
        preset_id = self.presets.currentData() if edit else None
        current = filter_presets(self.config).get(preset_id)
        name, accepted = QInputDialog.getText(
            self, tr("画像フィルター"), tr("プリセット名"),
            text=current.name if current else "",
        )
        if accepted and name.strip():
            preset_id = save_filter_preset(self.config, name, self.state.values, preset_id)
            self.preset_activated.emit(preset_id)

    def _assign(self, assign):
        preset_id = self.presets.currentData() if assign else None
        if self.slots.currentData() is not None and (preset_id or not assign):
            assign_filter_slot(self.config, self.slots.currentData(), preset_id)

    def sync(self):
        presets = filter_presets(self.config)
        self.presets.clear()
        self.presets.addItem(tr("未選択"), None)
        for preset_id, preset in presets.items():
            self.presets.addItem(preset.name, preset_id)
        slot = self.slots.currentData()
        self.slots.clear()
        slots = filter_slots(self.config)
        for digit in range(1, 10):
            preset = presets.get(slots.get(str(digit)))
            label = f"{digit} · {preset.name}" if preset else str(digit)
            self.slots.addItem(label, digit)
        self.slots.setCurrentIndex(max(0, self.slots.findData(slot)))
        self.scope.setCurrentIndex(1 if self.config.get(SCOPE) == "application" else 0)
        self.sync_values()

    def sync_values(self):
        preset_index = max(0, self.presets.findData(self.state.preset_id))
        self.presets.setCurrentIndex(preset_index)
        self.edit_button.setEnabled(preset_index != 0)
        self.assign_button.setEnabled(preset_index != 0)
        values = self.state.values
        for key, (slider, readout) in self.sliders.items():
            value = getattr(values, key)
            with QSignalBlocker(slider):
                slider.setValue(value)
            if key in ("black", "white"):
                label = str(value)
            elif key == "temperature":
                label = f"{value:+d}" if value else "0"
            else:
                label = f"{value / 100:.2f}"
            readout.setText(label)

    def hideEvent(self, event):
        self.original_held.emit(False)
        super().hideEvent(event)


def edit_favorite_folder_filter(parent, config, folder):
    dialog = QDialog(parent)
    dialog.setWindowTitle(tr("フォルダーの画像フィルター"))
    layout = QFormLayout(dialog)
    choices = QComboBox()
    choices.addItem(tr("自動適用しない"), FOLDER_FILTER_DISABLED)
    choices.addItem(tr("親の設定を引き継ぐ"), None)
    for preset_id, preset in filter_presets(config).items():
        choices.addItem(preset.name, preset_id)
    layout.addRow(tr("プリセット"), choices)
    recursive = QCheckBox(tr("サブフォルダーを含める"))
    layout.addRow(recursive)
    rule = folder_assignments(config).get(filter_path_key(folder))
    choices.setCurrentIndex(choices.findData(None))
    if isinstance(rule, dict):
        choice = FOLDER_FILTER_DISABLED if rule.get("disabled") is True else rule.get("preset")
        index = choices.findData(choice)
        if index >= 0:
            choices.setCurrentIndex(index)
        recursive.setChecked(rule.get("recursive") is True)
    recursive.setEnabled(choices.currentData() is not None)
    choices.currentIndexChanged.connect(lambda _index: recursive.setEnabled(choices.currentData() is not None))
    buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
    buttons.accepted.connect(dialog.accept)
    buttons.rejected.connect(dialog.reject)
    layout.addRow(buttons)
    if dialog.exec() == QDialog.DialogCode.Accepted:
        assign_folder_filter(config, folder, choices.currentData(), recursive=recursive.isChecked())
