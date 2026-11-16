# Copyright (c) 2026 Sattarov T.N.
# Licensed under the MIT License
from __future__ import annotations

from dataclasses import dataclass
from functools import partial
from typing import Optional

from qtpy.QtCore import Qt
from qtpy.QtWidgets import QComboBox, QLabel, QVBoxLayout, QWidget, QFormLayout, QToolButton, QScrollArea, QFrame, QSizePolicy, QPushButton

from .fits_services import fits_hdu_service_t
from .calibration_dialog import calibration_controller_t
from .frame_info import BASIC_FIELDS, DETAIL_FIELDS, EMPTY, dimensions, inspection_t
from .operations import operation_request_t, submit


@dataclass(slots = True, frozen = True)
class _selected_fits_layer_t:
    layer: object
    path: str
    hdu_index: int
    data: object


@dataclass(slots = True)
class fits_hdu_panel_widgets_t:
    panel: QWidget
    title: QLabel
    combo: QComboBox
    status: QLabel
    fields: dict[str, QLabel]
    details_button: QToolButton
    details: QWidget
    calibrate: QPushButton

    @classmethod
    def create(cls) -> "fits_hdu_panel_widgets_t":
        panel = QWidget()
        outer = QVBoxLayout(panel)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setMinimumHeight(240)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        content = QWidget()
        scroll.setWidget(content)
        outer.addWidget(scroll)
        layout = QVBoxLayout(content)

        title = QLabel("Source FITS / HDU")
        title.setAlignment(Qt.AlignmentFlag.AlignLeft)
        layout.addWidget(title)

        combo = QComboBox()
        combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        combo.setMinimumContentsLength(10)
        combo.setEnabled(False)
        layout.addWidget(combo)

        status = QLabel("Select a FITS image layer opened by this plugin.")
        status.setAlignment(Qt.AlignmentFlag.AlignLeft)
        status.setWordWrap(True)
        status.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        status.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(status)
        calibrate = QPushButton("Calibrate GMOS…")
        layout.addWidget(calibrate)
        fields = {}
        basic = QWidget()
        details = QWidget()
        for container, names in ((basic, BASIC_FIELDS), (details, DETAIL_FIELDS)):
            form = QFormLayout(container)
            form.setContentsMargins(0, 0, 0, 0)
            form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
            form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
            for name in names:
                value = QLabel(EMPTY)
                value.setWordWrap(True)
                value.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
                value.setMinimumWidth(0)
                value.setTextFormat(Qt.TextFormat.PlainText)
                value.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
                fields[name] = value
                form.addRow(name, value)
        layout.addWidget(basic)
        details_button = QToolButton()
        details_button.setText("Details")
        details_button.setCheckable(True)
        details_button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        details_button.setArrowType(Qt.ArrowType.RightArrow)
        layout.addWidget(details_button)
        layout.addWidget(details)
        details.hide()
        layout.addStretch()
        return cls(panel, title, combo, status, fields, details_button, details, calibrate)


class fits_hdu_panel_controller_t:
    def __init__(self, viewer, *, service: fits_hdu_service_t):
        self.viewer = viewer
        self.service = service
        self.widgets = fits_hdu_panel_widgets_t.create()


        self.current_layer: Optional[_selected_fits_layer_t] = None
        self.hdu_indices: list[int] = []
        self._disposed = False
        self._generation = 0
        self._observed_layer = None
        self._applying_payload = False
        self.widgets.details_button.toggled.connect(self._toggle_details)

        self.widgets.combo.currentIndexChanged.connect(self._on_combo_change)
        self.viewer.layers.selection.events.active.connect(self._on_active_selection_changed)
        self.widgets.panel.destroyed.connect(self._on_panel_destroyed)
        self.calibration = calibration_controller_t(viewer, self.widgets.calibrate, self.widgets.status, self._selected_fits_layer)
        self._on_active_selection_changed()

    @classmethod
    def setup(cls, viewer, *, service: fits_hdu_service_t) -> "fits_hdu_panel_controller_t":
        return cls(viewer, service = service)

    def cleanup(self) -> None:
        if self._disposed:
            return
        self._disposed = True
        self.calibration.dispose()
        self._watch_layer(None)
        self.widgets.details_button.toggled.disconnect(self._toggle_details)

        try:
            self.widgets.combo.currentIndexChanged.disconnect(self._on_combo_change)
        except Exception:
            pass

        try:
            self.viewer.layers.selection.events.active.disconnect(self._on_active_selection_changed)
        except Exception:
            pass

    def dispose(self) -> None:
        self.cleanup()

    def _on_panel_destroyed(self, *_args) -> None:
        self.cleanup()

    def _watch_layer(self, layer) -> None:
        if layer is self._observed_layer:
            return
        if self._observed_layer is not None:
            for name in ("data", "name"):
                getattr(self._observed_layer.events, name).disconnect(self._on_layer_changed)
        self._observed_layer = layer
        if layer is not None:
            for name in ("data", "name"):
                getattr(layer.events, name).connect(self._on_layer_changed)

    def _on_layer_changed(self, *_args) -> None:
        if not self._applying_payload:
            self._on_active_selection_changed()

    def _toggle_details(self, expanded: bool) -> None:
        self.widgets.details.setVisible(expanded)
        self.widgets.details_button.setArrowType(Qt.ArrowType.DownArrow if expanded else Qt.ArrowType.RightArrow)

    def _clear_info(self) -> None:
        for value in self.widgets.fields.values():
            value.setText(EMPTY)
            value.setToolTip("")

    def _clear_combo(self) -> None:
        self.widgets.combo.blockSignals(True)
        self.widgets.combo.clear()
        self.widgets.combo.setEnabled(False)
        self.widgets.combo.blockSignals(False)

    def _selected_fits_layer(self) -> Optional[_selected_fits_layer_t]:
        layer = getattr(self.viewer.layers.selection, "active", None)
        if layer is None:
            return None

        metadata = getattr(layer, "metadata", {}) or {}
        path = metadata.get("fits_path")
        hdu_index = metadata.get("fits_hdu_index")
        if not path or hdu_index is None:
            return None
        resolved_path = str(path)
        resolved_hdu_index = int(hdu_index)
        return _selected_fits_layer_t(layer, resolved_path, resolved_hdu_index, layer.data)

    def _on_active_selection_changed(self, *_args) -> None:
        if self._disposed:
            return

        self._generation += 1
        self._clear_info()
        selected = self._selected_fits_layer()
        self._watch_layer(selected.layer if selected is not None else None)
        if selected is None:
            self.current_layer = None
            self.hdu_indices = []
            self._clear_combo()
            self.widgets.status.setText("Select a FITS image layer opened by this plugin.")
            return

        self._refresh_for_layer(selected)

    def _refresh_for_layer(self, selected: _selected_fits_layer_t) -> None:
        self.current_layer = selected
        self.hdu_indices = []
        self._clear_combo()
        self.widgets.status.setText("Reading FITS information…")
        generation = self._generation
        request = operation_request_t(
            ("fits-options", id(self)), "FITS frame information",
            partial(self.service.inspect_hdu, selected.path, selected.hdu_index),
            partial(self._apply_options, selected, generation),
            partial(self._failed, selected, generation),
            partial(self._cancelled, selected, generation),
        )
        submit(self.viewer, request)

    def _is_current(self, selected, generation) -> bool:
        return (not self._disposed and generation == self._generation
                and selected.layer in self.viewer.layers
                and self.current_layer is not None
                and self.current_layer.layer is selected.layer
                and self.current_layer.path == selected.path
                and selected.layer.metadata.get("fits_path") == selected.path
                and selected.layer.metadata.get("fits_hdu_index") == selected.hdu_index
                and selected.layer.data is selected.data)

    def _apply_options(self, selected, generation, options: inspection_t) -> None:
        if not self._is_current(selected, generation):
            return
        indices, labels = options.indices, options.labels
        self.hdu_indices = list(indices)
        self.widgets.combo.blockSignals(True)
        try:
            self.widgets.combo.clear()
            self.widgets.combo.addItems(labels)
            self.widgets.combo.setEnabled(bool(indices))
            if selected.hdu_index in indices:
                self.widgets.combo.setCurrentIndex(indices.index(selected.hdu_index))
        finally:
            self.widgets.combo.blockSignals(False)
        fields = dict(options.fields)
        fields.update({"Layer": str(selected.layer.name), "Layer size": dimensions(selected.data.shape),
                       "Layer dtype": str(selected.data.dtype), "File": selected.path})
        for name, value in fields.items():
            self.widgets.fields[name].setText(value)
            self.widgets.fields[name].setToolTip(value)
        report = selected.layer.metadata.get('fits_calibration') or {}
        steps = ', '.join(s['name'] for s in report.get('steps', ()) if s.get('status') == 'not_applied')
        summary = f"Calibration: {report.get('status', 'unknown')}"
        if steps:
            summary += f"; not applied: {steps}"
        self.widgets.status.setText(summary + "\nHeader fields below describe the source HDU.")

    def _restore_combo(self, selected) -> None:
        self.widgets.combo.blockSignals(True)
        try:
            if selected.hdu_index in self.hdu_indices:
                self.widgets.combo.setCurrentIndex(self.hdu_indices.index(selected.hdu_index))
            self.widgets.combo.setEnabled(bool(self.hdu_indices))
        finally:
            self.widgets.combo.blockSignals(False)

    def _failed(self, selected, generation, exc) -> None:
        if self._is_current(selected, generation):
            self._restore_combo(selected)
            self.widgets.status.setText(f"FITS operation failed: {exc}")

    def _cancelled(self, selected, generation) -> None:
        if self._is_current(selected, generation):
            self._restore_combo(selected)
            self.widgets.status.setText("FITS operation cancelled")

    def _on_combo_change(self, combo_index: int) -> None:
        if self._disposed or self.current_layer is None:
            return
        if combo_index < 0 or combo_index >= len(self.hdu_indices):
            return
        target_hdu = self.hdu_indices[combo_index]
        selected = self.current_layer
        if target_hdu == selected.hdu_index:
            return
        self._generation += 1
        generation = self._generation
        self.widgets.combo.setEnabled(False)
        self.widgets.status.setText(f"Loading HDU {target_hdu}…")
        request = operation_request_t(
            ("fits-switch", id(self)), f"Switch to HDU {target_hdu}",
            partial(self.service.load_hdu_payload, path=selected.path, hdu_index=target_hdu),
            partial(self._apply_hdu, selected, generation, target_hdu),
            partial(self._failed, selected, generation),
            partial(self._cancelled, selected, generation),
            modal=True,
        )
        submit(self.viewer, request)

    def _apply_hdu(self, selected, generation, target_hdu, payload) -> None:
        if not self._is_current(selected, generation):
            return
        layer = selected.layer
        if layer.metadata.get("fits_hdu_index") != selected.hdu_index:
            return
        data, metadata = payload
        previous = (layer.data, layer.metadata, layer.name)
        self._applying_payload = True
        try:
            # Data listeners must see the new FITS identity and WCS together.
            self.service.replace_layer_fits_metadata(layer, metadata)
            layer.data = data
            layer.name = f"FITS [{target_hdu}]"
        except Exception:
            layer.metadata = previous[1]
            layer.data = previous[0]
            layer.name = previous[2]
            raise
        finally:
            self._applying_payload = False
        self.current_layer = _selected_fits_layer_t(layer, selected.path, target_hdu, data)
        self._restore_combo(self.current_layer)
        self._clear_info()
        self._refresh_for_layer(self.current_layer)
