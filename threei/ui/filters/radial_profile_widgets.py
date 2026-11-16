# Copyright (c) 2026 Sattarov T.N.
# Licensed under the MIT License
from __future__ import annotations

from magicgui.widgets import ComboBox, Container, FloatSlider, LineEdit
from qtpy.QtWidgets import QFormLayout, QTabWidget, QVBoxLayout, QWidget

from threei.processing.radial_profile_backends import (
    default_radial_profile_backend_for_ui,
    radial_profile_backend_choices,
)
from threei.ui.filters.radial_profile_params import (
    DEFAULT_DIVISION_EPS,
    RADIUS_MODE_CHOICES,
)


class radial_profile_panel_widgets_t:
    _TAB_MODES = (
        "radial_residual",
        "radial_profile_division",
        "relative_radial_residual",
    )

    def __init__(self, on_change):
        self._on_change = on_change
        self._widget = Container(layout="vertical")
        self._tabs = QTabWidget()
        self._syncing_division_eps = False
        self.backend = ComboBox(
            name="backend",
            label="Backend",
            choices=radial_profile_backend_choices(),
            value=default_radial_profile_backend_for_ui(),
        )
        self.output_mode = ComboBox(
            name="output_mode",
            label="Output",
            choices=[
                ("Radial residual", "radial_residual"),
                ("Division", "radial_profile_division"),
                ("Relative", "relative_radial_residual"),
            ],
            value="radial_residual",
            visible=False,
        )
        self.division_eps = LineEdit(
            name="division_eps",
            label="Division eps",
            value=f"{DEFAULT_DIVISION_EPS:g}",
        )
        self.relative_division_eps = LineEdit(
            name="relative_division_eps",
            label="Division eps",
            value=f"{DEFAULT_DIVISION_EPS:g}",
        )
        self.bin_width_px = FloatSlider(
            name="bin_width_px",
            label="Bin width",
            min=1.0,
            max=16.0,
            step=0.5,
            value=1.0,
            tracking=True,
        )
        self.profile_smoothing_sigma_px = FloatSlider(
            name="profile_smoothing_sigma_px",
            label="Profile smoothing",
            min=0.0,
            max=20.0,
            step=0.25,
            value=0.0,
            tracking=True,
        )
        self.clip = FloatSlider(
            name="clip",
            label="Clip",
            min=0.0,
            max=10.0,
            step=0.25,
            value=0.0,
            tracking=True,
        )
        self.radius_mode = ComboBox(
            name="radius_mode",
            label="Radius mode",
            choices=RADIUS_MODE_CHOICES,
            value="none",
        )
        self.processing_radius_px = FloatSlider(
            name="processing_radius_px",
            label="Radius",
            min=0.0,
            max=8192.0,
            step=1.0,
            value=0.0,
            tracking=True,
        )
    @classmethod
    def create(cls, on_change):
        panel = cls(on_change)
        return panel.create_widget()

    def create_widget(self):
        self._build_compact_layout()
        self._connect_changes()
        self._expose_widgets()
        return self._widget

    def submit_current(self):
        self._submit_current_values()

    def _connect_changes(self) -> None:
        for widget in (
            self.backend,
            self.bin_width_px,
            self.profile_smoothing_sigma_px,
            self.clip,
            self.radius_mode,
            self.processing_radius_px,
        ):
            widget.changed.connect(self._submit_current_values)
        self.division_eps.changed.connect(self._on_division_eps_changed)
        self.relative_division_eps.changed.connect(self._on_relative_division_eps_changed)
        self._tabs.currentChanged.connect(self._on_tab_changed)

    def _build_compact_layout(self) -> None:
        native_layout = self._widget.native.layout()
        native_layout.setContentsMargins(0, 0, 0, 0)
        native_layout.setSpacing(6)

        form_layout = QFormLayout()
        form_layout.setContentsMargins(0, 0, 0, 0)
        form_layout.setSpacing(6)
        for label, widget in (
            ("Backend", self.backend),
            ("Bin width", self.bin_width_px),
            ("Profile smoothing", self.profile_smoothing_sigma_px),
            ("Clip", self.clip),
            ("Radius mode", self.radius_mode),
            ("Radius", self.processing_radius_px),
        ):
            form_layout.addRow(str(label), widget.native)
        native_layout.addLayout(form_layout)
        self._add_mode_tabs(native_layout)

    def _add_mode_tabs(self, native_layout) -> None:
        residual_index = self._tabs.addTab(
            self._form_tab_page(rows=[]),
            "residual",
        )
        self._tabs.setTabToolTip(residual_index, "Radial residual")
        division_index = self._tabs.addTab(
            self._form_tab_page(rows=[("Division eps", self.division_eps)]),
            "division",
        )
        self._tabs.setTabToolTip(division_index, "Division by radial profile")
        relative_index = self._tabs.addTab(
            self._form_tab_page(rows=[("Division eps", self.relative_division_eps)]),
            "relative",
        )
        self._tabs.setTabToolTip(relative_index, "Relative radial residual")
        native_layout.addWidget(self._tabs)

    @staticmethod
    def _form_tab_page(*, rows) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 6, 0, 0)
        layout.setSpacing(6)

        form_layout = QFormLayout()
        form_layout.setContentsMargins(0, 0, 0, 0)
        form_layout.setSpacing(6)
        for label, widget in rows:
            form_layout.addRow(str(label), widget.native)
        layout.addLayout(form_layout)
        layout.addStretch(1)
        return page

    def _expose_widgets(self) -> None:
        for name in (
            "backend",
            "output_mode",
            "division_eps",
            "relative_division_eps",
            "bin_width_px",
            "profile_smoothing_sigma_px",
            "clip",
            "radius_mode",
            "processing_radius_px",
        ):
            if not hasattr(self._widget, name):
                setattr(self._widget, name, getattr(self, name))
        self._widget._radial_profile_mode_tabs = self._tabs
        self._widget._radial_profile_panel_widgets = self

    def _on_tab_changed(self, index: int) -> None:
        if 0 <= int(index) < len(self._TAB_MODES):
            self.output_mode.value = self._TAB_MODES[int(index)]
        self._submit_current_values()

    def _on_division_eps_changed(self, *_args) -> None:
        if self._syncing_division_eps:
            return
        self._sync_division_eps_from(self.division_eps)
        self._submit_current_values()

    def _on_relative_division_eps_changed(self, *_args) -> None:
        if self._syncing_division_eps:
            return
        self._sync_division_eps_from(self.relative_division_eps)
        self._submit_current_values()

    def _sync_division_eps_from(self, source: LineEdit) -> None:
        if self._syncing_division_eps:
            return
        self._syncing_division_eps = True
        try:
            value = source.value
            for widget in (self.division_eps, self.relative_division_eps):
                if widget is not source and widget.value != value:
                    widget.value = value
        finally:
            self._syncing_division_eps = False

    def _submit_current_values(self, *_args) -> None:
        self._on_change(
            backend=self.backend.value,
            output_mode=self.output_mode.value,
            division_eps=self._current_division_eps_value(),
            bin_width_px=self.bin_width_px.value,
            profile_smoothing_sigma_px=self.profile_smoothing_sigma_px.value,
            clip=self.clip.value,
            radius_mode=self.radius_mode.value,
            processing_radius_px=self.processing_radius_px.value,
        )

    def _current_division_eps_value(self):
        if self.output_mode.value == "relative_radial_residual":
            return self.relative_division_eps.value
        return self.division_eps.value


__all__ = [
    "radial_profile_panel_widgets_t",
]
