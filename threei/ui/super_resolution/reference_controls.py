"""MFSR output widgets edit and render the authoritative reference context."""
from qtpy.QtCore import QSignalBlocker
from qtpy.QtWidgets import QComboBox, QSpinBox

from threei.ui.super_resolution.reference_context import context_t


class controller_t:
    def __init__ (self, context: context_t, output_mode: QComboBox, roi_radius: QSpinBox):
        self._context = context
        self._output_mode = output_mode
        self._roi_radius = roi_radius
        self._disposed = False
        output_mode.currentIndexChanged.connect (self._output_changed)
        roi_radius.valueChanged.connect (self._radius_changed)
        context.add_changed_callback (self._render)
        self._render ()

    def _output_changed (self, _index: int) -> None:
        self._context.set_output_mode (self._output_mode.currentData ())

    def _radius_changed (self, value: int) -> None:
        self._context.set_roi_radius_lr (value)

    def _render (self) -> None:
        mode_blocker = QSignalBlocker (self._output_mode)
        radius_blocker = QSignalBlocker (self._roi_radius)
        self._output_mode.setCurrentIndex (self._output_mode.findData (self._context.output_mode))
        self._roi_radius.setValue (self._context.roi_radius_lr)
        del radius_blocker, mode_blocker

    def cleanup (self) -> None:
        if self._disposed:
            return
        self._disposed = True
        self._context.remove_changed_callback (self._render)
        self._output_mode.currentIndexChanged.disconnect (self._output_changed)
        self._roi_radius.valueChanged.disconnect (self._radius_changed)
