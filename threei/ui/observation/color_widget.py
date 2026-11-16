from __future__ import annotations

from typing import Any


class observation_color_widget_t:
    """Small Qt color button with the widget interface used by the panel."""

    def __init__(self, *, value: str):
        from qtpy.QtWidgets import QColorDialog, QPushButton

        self._color_dialog_cls = QColorDialog
        self.native = QPushButton()
        self.changed = self.native.clicked
        self._value = "#ffffff"
        self.value = value
        self.native.clicked.connect(self._choose_color)
        try:
            self.native.setMaximumWidth(92)
        except Exception:
            pass

    @property
    def value(self) -> str:
        return str(self._value)

    @value.setter
    def value(self, value: Any) -> None:
        normalized = self.normalize(value, fallback=self._value)
        self._value = normalized
        self._refresh_button()

    @property
    def enabled(self) -> bool:
        return bool(self.native.isEnabled())

    @enabled.setter
    def enabled(self, value: bool) -> None:
        self.native.setEnabled(bool(value))

    @staticmethod
    def normalize(value: Any, *, fallback: str = "#ffffff") -> str:
        try:
            from qtpy.QtGui import QColor

            color = QColor(str(value or "").strip())
            if color.isValid():
                return str(color.name()).lower()
        except Exception:
            pass
        return str(fallback)

    def _choose_color(self, _checked: bool = False) -> None:
        try:
            from qtpy.QtGui import QColor

            selected = self._color_dialog_cls.getColor(QColor(self._value), self.native)
            if selected.isValid():
                self.value = str(selected.name())
        except Exception:
            return

    def _refresh_button(self) -> None:
        native = getattr(self, "native", None)
        if native is None:
            return
        try:
            native.setText(str(self._value).upper())
            native.setStyleSheet(
                "QPushButton {"
                f"background-color: {self._value};"
                f"color: {self._contrast_text_color(self._value)};"
                "padding: 2px 6px;"
                "}"
            )
        except Exception:
            pass

    @staticmethod
    def _contrast_text_color(value: str) -> str:
        text = str(value or "").lstrip("#")
        if len(text) != 6:
            return "black"
        try:
            red = int(text[0:2], 16)
            green = int(text[2:4], 16)
            blue = int(text[4:6], 16)
        except ValueError:
            return "black"
        luminance = 0.299 * red + 0.587 * green + 0.114 * blue
        return "black" if luminance >= 150.0 else "white"
