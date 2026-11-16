# Copyright (c) 2026 Sattarov T.N.
# Licensed under the MIT License
from __future__ import annotations

from qtpy.QtCore import QPoint, Qt, Signal
from qtpy.QtGui import QGuiApplication
from qtpy.QtWidgets import QDialog, QHBoxLayout, QLabel, QVBoxLayout, QWidget
from superqt import QRangeSlider

from threei.ui.layer_controls.contrast_model import contrast_control_state_t
from threei.ui.layer_controls.contrast_scale import (
    contrast_control_scale_t,
    format_contrast_value,
)


class contrast_control_slider_t(QRangeSlider):
    popup_requested = Signal()

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.RightButton:
            self.popup_requested.emit()
            event.accept()
            return
        super().mousePressEvent(event)


class contrast_control_popup_t(QDialog):
    def __init__(self, parent: QWidget, *, on_ticks_changed):
        super().__init__(parent)
        self._on_ticks_changed = on_ticks_changed
        self._syncing = False
        self._scale: contrast_control_scale_t | None = None

        self.setObjectName("levels-wide-popup")
        self.setModal(False)
        self.setWindowFlags(Qt.Popup | Qt.FramelessWindowHint)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 6, 10, 10)
        layout.setSpacing(4)

        self.slider = QRangeSlider(Qt.Horizontal)
        self.slider.setRange(0, 1)
        self.slider.setValue((0, 1))

        self.low_label = QLabel("")
        self.high_label = QLabel("")
        value_layout = QHBoxLayout()
        value_layout.setContentsMargins(0, 0, 0, 0)
        value_layout.setSpacing(6)
        value_layout.addWidget(self.low_label)
        value_layout.addStretch(1)
        value_layout.addWidget(self.high_label)

        layout.addWidget(self.slider)
        layout.addLayout(value_layout)

        self.slider.valueChanged.connect(self._on_slider_value_changed)
        self.set_state(contrast_control_state_t(enabled=False))

    def set_state(self, state: contrast_control_state_t) -> None:
        scale = state.scale
        ticks = state.ticks
        enabled = bool(state.enabled and scale is not None and ticks is not None)
        self._scale = scale if enabled else None
        self._syncing = True
        try:
            self.slider.setEnabled(enabled)
            if not enabled or scale is None or ticks is None:
                self.low_label.setText("")
                self.high_label.setText("")
                self.close()
                return
            self.slider.setRange(scale.tick_min, scale.tick_max)
            self.slider.setValue(tuple(int(value) for value in ticks))
            self.set_value_labels(scale, ticks)
        finally:
            self._syncing = False

    def set_value_labels(
        self,
        scale: contrast_control_scale_t,
        ticks: tuple[int, int],
    ) -> None:
        limits = scale.limits_for_ticks(ticks)
        self.low_label.setText(format_contrast_value(limits[0]))
        self.high_label.setText(format_contrast_value(limits[1]))

    def show_at_window_top(
        self,
        window,
        *,
        width_ratio: float = 0.9,
        minimum_width_px: int = 650,
    ) -> bool:
        if window is None or self._scale is None or not self.slider.isEnabled():
            return False
        try:
            origin = window.mapToGlobal(QPoint(0, 0))
            window_width = int(window.width())
        except Exception:
            return False

        width = max(int(minimum_width_px), int(round(window_width * float(width_ratio))))
        height = max(1, int(self.sizeHint().height()))
        screen = QGuiApplication.screenAt(origin + QPoint(max(0, window_width // 2), 0))
        if screen is None:
            screen = QGuiApplication.primaryScreen()
        if screen is not None:
            available = screen.availableGeometry()
            width = min(width, int(available.width()))
            left = _clamp_int(
                int(origin.x()) + (window_width - width) // 2,
                int(available.left()),
                int(available.right()) - width + 1,
            )
            top = _clamp_int(
                int(origin.y()) + 24,
                int(available.top()),
                int(available.bottom()) - height + 1,
            )
        else:
            left = int(origin.x()) + (window_width - width) // 2
            top = int(origin.y()) + 24

        self.setGeometry(left, top, width, height)
        self.show()
        self.raise_()
        self.slider.setFocus()
        return True

    def cleanup(self) -> None:
        try:
            self.slider.valueChanged.disconnect(self._on_slider_value_changed)
        except Exception:
            pass
        self.close()
        self._scale = None

    def keyPressEvent(self, event) -> None:
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.slider.setFocus()
            event.accept()
            return
        super().keyPressEvent(event)

    def _on_slider_value_changed(self, value) -> None:
        if self._syncing or self._scale is None:
            return
        ticks = _ticks_from_slider_value(value)
        if ticks is None:
            return
        self.set_value_labels(self._scale, ticks)
        self._on_ticks_changed(ticks)


def _ticks_from_slider_value(value) -> tuple[int, int] | None:
    if not isinstance(value, (tuple, list)) or len(value) < 2:
        return None
    try:
        return (int(value[0]), int(value[1]))
    except Exception:
        return None


def _clamp_int(value: int, minimum: int, maximum: int) -> int:
    resolved_maximum = max(int(minimum), int(maximum))
    return int(max(int(minimum), min(resolved_maximum, int(value))))


__all__ = [
    "contrast_control_popup_t",
    "contrast_control_slider_t",
]
