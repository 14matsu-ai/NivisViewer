"""Viewer-local held-key chords, using Qt events rather than global input."""

from PySide6.QtCore import QEvent, QObject, Qt
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import (
    QAbstractSpinBox, QApplication, QComboBox, QDialog, QLineEdit,
    QPlainTextEdit, QTextEdit, QWidget,
)


class SlideshowKeys(QObject):
    def __init__(
        self,
        window,
        *,
        start,
        toggle,
        choose,
        chord_enabled=lambda: True,
        toggle_enabled=lambda: True,
        choose_enabled=lambda: True,
        filter_slot=None,
        single_key=lambda _key: None,
        single_key_enabled=lambda _key: False,
    ):
        super().__init__(window)
        self.window = window
        self.start = start
        self.toggle = toggle
        self.choose = choose
        self.chord_enabled = chord_enabled
        self.toggle_enabled = toggle_enabled
        self.choose_enabled = choose_enabled
        self.filter_slot = filter_slot
        self.single_key = single_key
        self.single_key_enabled = single_key_enabled
        self.digits: list[int] = []
        self.used_digits: set[int] = set()
        self.reset()
        QApplication.instance().installEventFilter(self)

    def reset(self):
        self.digits.clear()
        self.s_held = False
        self.used = False
        self.f_held = False
        self.f_used = False
        self.used_digits.clear()

    def _eligible(self, watched, *, allow_focus_transition=False):
        if not isinstance(watched, QWidget) or watched.window() is not self.window:
            return False
        if QApplication.activeModalWidget() is not None or QApplication.activePopupWidget() is not None:
            return False
        focus = QApplication.focusWidget()
        # Changing native window chrome can briefly leave no focused child.
        # The event is still addressed to this Viewer in that interval.
        if focus is None and allow_focus_transition:
            focus = watched
        if focus is None or focus.window() is not self.window:
            return False
        current = focus
        while current is not self.window:
            if isinstance(current, (QLineEdit, QTextEdit, QPlainTextEdit, QAbstractSpinBox, QDialog)):
                return False
            if isinstance(current, QComboBox) and current.isEditable():
                return False
            current = current.parentWidget()
            if current is None:
                return False
        return True

    def eventFilter(self, watched, event):
        kind = event.type()
        if (
            (watched is self.window and kind == QEvent.Type.WindowDeactivate)
            or (isinstance(watched, QWidget) and watched.window() is self.window
                and kind == QEvent.Type.FocusOut)
        ):
            self.reset()
        if not isinstance(event, QKeyEvent) or kind not in {
            QEvent.Type.ShortcutOverride, QEvent.Type.KeyPress, QEvent.Type.KeyRelease,
        }:
            return False
        key = event.key()
        is_s = key == Qt.Key.Key_S
        has_filter = self.filter_slot is not None
        is_f = has_filter and key == Qt.Key.Key_F
        minimum_digit = Qt.Key.Key_0 if has_filter else Qt.Key.Key_1
        digit = int(key) - int(Qt.Key.Key_0) if minimum_digit <= key <= Qt.Key.Key_9 else None
        if not (is_s or is_f or digit is not None):
            return False
        if not self._eligible(watched, allow_focus_transition=is_f or has_filter and digit is not None):
            return False
        slideshow = bool(self.chord_enabled())
        if (is_s and not slideshow) or (not has_filter and not slideshow):
            return False
        modifiers = event.modifiers() & ~Qt.KeyboardModifier.KeypadModifier
        if (digit is not None or is_f) and modifiers != Qt.KeyboardModifier.NoModifier:
            # Only unmodified digits belong to the held-key chord. Leave
            # Shift/Ctrl/Alt digit shortcuts to Qt, including their override.
            self.reset()
            return False
        is_shift_s = is_s and modifiers == Qt.KeyboardModifier.ShiftModifier
        if is_shift_s and not bool(self.choose_enabled()):
            # Shift+S belongs to the normal shortcut dispatcher once the
            # interval action has been moved away from it.
            return False
        if modifiers not in (Qt.KeyboardModifier.NoModifier, Qt.KeyboardModifier.ShiftModifier):
            self.reset()
            return False
        deferred_digit = has_filter and digit is not None and (
            digit == 0 or self.single_key_enabled(key)
        )
        if kind == QEvent.Type.ShortcutOverride:
            if is_shift_s and bool(self.choose_enabled()):
                event.accept()
                return True
            if is_s and modifiers == Qt.KeyboardModifier.NoModifier and (
                self.s_held or self.digits or bool(self.toggle_enabled())
            ):
                event.accept()
                return True
            if is_f or digit is not None:
                event.accept()
                return True
            return False
        if event.isAutoRepeat():
            return (
                is_shift_s
                or bool(self.digits)
                or is_f
                or (is_s and (self.s_held or bool(self.toggle_enabled())))
            )
        if kind == QEvent.Type.KeyRelease:
            if digit is not None:
                held = digit in self.digits
                if held:
                    self.digits.remove(digit)
                used = digit in self.used_digits
                self.used_digits.discard(digit)
                if held and deferred_digit and not used:
                    self.single_key(key)
                return deferred_digit or used or self.f_held
            if is_f:
                single = self.f_held and not self.f_used
                self.f_held = self.f_used = False
                if single:
                    self.single_key(key)
                return True
            toggle = self.s_held and not self.used
            self.s_held = False
            self.used = False
            if toggle and bool(self.toggle_enabled()):
                self.toggle()
            return True
        if is_s:
            if self.s_held:
                return True
            self.s_held = True
            if modifiers == Qt.KeyboardModifier.ShiftModifier:
                self.reset()  # A modal dialog owns subsequent releases.
                self.choose()
                return True
        elif is_f:
            if self.f_held:
                return True
            self.f_held = True
        elif modifiers == Qt.KeyboardModifier.NoModifier:
            if digit not in self.digits:
                self.digits.append(digit)
        if self.f_held and self.digits and not self.f_used:
            selected = self.digits[-1]
            self.f_used = True
            if self.s_held:
                self.used = True
            self.filter_slot(selected)
        if self.f_held and self.f_used:
            self.used_digits.update(self.digits)
        slideshow_digit = next((value for value in reversed(self.digits) if value), None)
        if self.s_held and slideshow_digit is not None and not self.used and not self.f_held:
            self.used = True
            self.used_digits.add(slideshow_digit)
            self.start(slideshow_digit)
        # Bare S is committed on release, so S-first chords never briefly
        # toggle the old interval before starting the requested interval.
        return is_f or deferred_digit or self.f_held or is_s or self.s_held
