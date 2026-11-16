# Copyright (c) 2026 Sattarov T.N.
# Licensed under the MIT License
from __future__ import annotations

from typing import Any

from magicgui.widgets import ComboBox, Container, FloatSlider, IntSlider, Label
from qtpy.QtWidgets import QFormLayout, QTabWidget, QVBoxLayout, QWidget

from threei.processing.unsharp_mask import (
    MULTISCALE_UNSHARP_MAX_LEVELS,
    MULTISCALE_UNSHARP_MIN_LEVELS,
    UNSHARP_THRESHOLD_MODE_HARD,
    UNSHARP_THRESHOLD_MODE_SOFT,
    UNSHARP_THRESHOLD_UNITS_DATA,
    UNSHARP_THRESHOLD_UNITS_NOISE_SIGMA,
    normalized_multiscale_levels,
)
from threei.processing.unsharp_backends import (
    default_unsharp_blur_backend_for_ui,
    opencv_available,
    unsharp_blur_backend_choices,
)


from threei.ui.filters.unsharp_params import (
    MULTISCALE_PRESET_BALANCED,
    MULTISCALE_PRESET_CUSTOM,
    _DEFAULT_MULTISCALE_AMOUNTS,
    _MULTISCALE_PRESET_AMOUNTS,
    _MULTISCALE_PRESET_CHOICES,
    _normalized_multiscale_preset,
)

class unsharp_panel_widgets_t:
    _TAB_MODES = ("single", "multiscale")

    def __init__ (self, on_change):
        self._on_change = on_change
        self._widget: Any = Container (layout = "vertical")
        self._tabs = QTabWidget ()
        self._updating_multiscale_preset = False

        self.mode = ComboBox (
            name = "mode",
            choices = [("single", "single"), ("multiscale", "multiscale")],
            value = "single",
            visible = False,
        )
        self.blur_backend = ComboBox (
            name = "blur_backend",
            choices = unsharp_blur_backend_choices (),
            value = default_unsharp_blur_backend_for_ui (),
        )
        backend_status = "" if opencv_available () else "OpenCV backend unavailable"
        self.blur_backend_status = Label (
            name = "blur_backend_status",
            value = backend_status,
        )
        self.threshold = FloatSlider (
            name = "threshold",
            value = 0.0,
            min = 0.0,
            max = 10.0,
            tracking = True,
        )
        self.threshold_mode = ComboBox (
            name = "threshold_mode",
            choices = [
                ("hard threshold", UNSHARP_THRESHOLD_MODE_HARD),
                ("soft threshold", UNSHARP_THRESHOLD_MODE_SOFT),
            ],
            value = UNSHARP_THRESHOLD_MODE_HARD,
        )
        self.threshold_units = ComboBox (
            name = "threshold_units",
            choices = [
                ("data units", UNSHARP_THRESHOLD_UNITS_DATA),
                ("noise sigma", UNSHARP_THRESHOLD_UNITS_NOISE_SIGMA),
            ],
            value = UNSHARP_THRESHOLD_UNITS_DATA,
        )
        self.sigma = FloatSlider (
            name = "sigma",
            label = "",
            value = 1.0,
            min = 0.1,
            max = 10.0,
            tracking = True,
        )
        self.amount = FloatSlider (
            name = "amount",
            label = "",
            value = 1.0,
            min = 0.0,
            max = 5.0,
            tracking = True,
        )
        self.base_sigma = FloatSlider (
            name = "base_sigma",
            label = "",
            value = 1.0,
            min = 0.1,
            max = 10.0,
            tracking = True,
        )
        self.scale_ratio = FloatSlider (
            name = "scale_ratio",
            label = "",
            value = 2.0,
            min = 1.0,
            max = 4.0,
            step = 0.1,
            tracking = True,
        )
        self.multiscale_preset = ComboBox (
            name = "multiscale_preset",
            choices = _MULTISCALE_PRESET_CHOICES,
            value = MULTISCALE_PRESET_BALANCED,
        )
        self.multiscale_levels = IntSlider (
            name = "multiscale_levels",
            label = "",
            value = MULTISCALE_UNSHARP_MIN_LEVELS,
            min = MULTISCALE_UNSHARP_MIN_LEVELS,
            max = MULTISCALE_UNSHARP_MAX_LEVELS,
            tracking = False,
        )
        self.level_amounts = tuple (
            FloatSlider (
                name = f"level_{index}_amount",
                label = "",
                value = _DEFAULT_MULTISCALE_AMOUNTS [index - 1],
                min = 0.0,
                max = 5.0,
                tracking = True,
            )
            for index in range (
                1,
                MULTISCALE_UNSHARP_MAX_LEVELS + 1,
            )
        )
        self.fine_amount = self.level_amounts [0]
        self.mid_amount = self.level_amounts [1]
        self.coarse_amount = self.level_amounts [2]
        self._multiscale_level_amount_labels = ()

    @classmethod
    def create (cls, on_change):
        panel = cls (on_change)
        return panel.create_widget ()

    def create_widget (self):
        self._add_common_controls ()
        self._add_mode_tabs ()
        self._connect_changes ()
        self._expose_widgets ()
        return self._widget

    def _add_common_controls (self) -> None:
        self._widget.append (self.blur_backend)
        if str (self.blur_backend_status.value):
            self._widget.append (self.blur_backend_status)
        self._widget.append (self.threshold_mode)
        self._widget.append (self.threshold_units)
        self._widget.append (self.threshold)

    def _add_mode_tabs (self) -> None:
        single_index = self._tabs.addTab (
            self._form_tab_page (
                rows = [
                    ("sigma", self.sigma),
                    ("amount", self.amount),
                ],
            ),
            "single",
        )
        self._tabs.setTabToolTip (single_index, "Classic unsharp mask")
        multiscale_rows = [
            ("preset", self.multiscale_preset),
            ("levels", self.multiscale_levels),
            ("base sigma", self.base_sigma),
            ("scale ratio", self.scale_ratio),
        ]
        multiscale_rows.extend (
            (f"level {index} amount", widget)
            for index, widget in enumerate (self.level_amounts, start = 1)
        )
        multiscale_page = self._form_tab_page (rows = multiscale_rows)
        self._capture_multiscale_amount_labels (multiscale_page)
        self._sync_multiscale_amount_rows ()
        multiscale_index = self._tabs.addTab (
            multiscale_page,
            "multiscale",
        )
        self._tabs.setTabToolTip (multiscale_index, "Multi-scale Gaussian detail bands")
        native_layout = self._widget.native.layout ()
        native_layout.addWidget (self._tabs)

    @staticmethod
    def _form_tab_page (*, rows) -> QWidget:
        page = QWidget ()
        layout = QVBoxLayout (page)
        layout.setContentsMargins (0, 6, 0, 0)
        layout.setSpacing (6)

        form_layout = QFormLayout ()
        form_layout.setContentsMargins (0, 0, 0, 0)
        form_layout.setSpacing (6)
        for label, widget in rows:
            form_layout.addRow (str (label), widget.native)
        layout.addLayout (form_layout)
        layout.addStretch (1)
        return page

    def _capture_multiscale_amount_labels (self, page: QWidget) -> None:
        form_layout = page.layout ().itemAt (0).layout ()
        self._multiscale_level_amount_labels = tuple (
            form_layout.labelForField (widget.native)
            for widget in self.level_amounts
        )

    def _sync_multiscale_amount_rows (self) -> None:
        level_count = normalized_multiscale_levels (self.multiscale_levels.value)
        for index, widget in enumerate (self.level_amounts, start = 1):
            visible = index <= level_count
            widget.native.setVisible (visible)
            label = self._multiscale_level_amount_labels [index - 1]
            if label is not None:
                label.setVisible (visible)

    def _connect_changes (self) -> None:
        for widget in (
            self.threshold,
            self.threshold_mode,
            self.threshold_units,
            self.blur_backend,
            self.sigma,
            self.amount,
            self.base_sigma,
            self.scale_ratio,
        ):
            widget.changed.connect (self._submit_current_values)
        self.multiscale_preset.changed.connect (self._on_multiscale_preset_changed)
        for widget in self.level_amounts:
            widget.changed.connect (self._on_multiscale_amount_changed)
        self.multiscale_levels.changed.connect (self._on_multiscale_levels_changed)
        self._tabs.currentChanged.connect (self._on_tab_changed)

    def submit_current (self) -> None:
        self._submit_current_values ()

    def _expose_widgets (self) -> None:
        for name in (
            "mode",
            "threshold",
            "threshold_mode",
            "threshold_units",
            "blur_backend",
            "blur_backend_status",
            "sigma",
            "amount",
            "base_sigma",
            "scale_ratio",
            "multiscale_preset",
            "multiscale_levels",
            "fine_amount",
            "mid_amount",
            "coarse_amount",
        ):
            if not hasattr (self._widget, name):
                setattr (self._widget, name, getattr (self, name))
        for index, widget in enumerate (self.level_amounts, start = 1):
            name = f"level_{index}_amount"
            if not hasattr (self._widget, name):
                setattr (self._widget, name, widget)
        self._widget.level_amounts = self.level_amounts
        self._widget._unsharp_mode_tabs = self._tabs
        self._widget._unsharp_panel_widgets = self

    def _on_tab_changed (self, index: int) -> None:
        if 0 <= int (index) < len (self._TAB_MODES):
            self.mode.value = self._TAB_MODES [int (index)]
        self._submit_current_values ()

    def _on_multiscale_levels_changed (self, *_args) -> None:
        self._sync_multiscale_amount_rows ()
        self._submit_current_values ()

    def _on_multiscale_preset_changed (self, *_args) -> None:
        if self._updating_multiscale_preset:
            return
        preset = _normalized_multiscale_preset (self.multiscale_preset.value)
        if preset == MULTISCALE_PRESET_CUSTOM:
            self._submit_current_values ()
            return
        self._updating_multiscale_preset = True
        try:
            for widget, amount in zip (
                self.level_amounts,
                _MULTISCALE_PRESET_AMOUNTS [preset],
                strict = False,
            ):
                widget.value = float (amount)
        finally:
            self._updating_multiscale_preset = False
        self._submit_current_values ()

    def _on_multiscale_amount_changed (self, *_args) -> None:
        if self._updating_multiscale_preset:
            return
        if self.multiscale_preset.value != MULTISCALE_PRESET_CUSTOM:
            self._updating_multiscale_preset = True
            try:
                self.multiscale_preset.value = MULTISCALE_PRESET_CUSTOM
            finally:
                self._updating_multiscale_preset = False
        self._submit_current_values ()

    def _submit_current_values (self, *_args) -> None:
        multiscale_amounts = tuple (
            float (widget.value)
            for widget in self.level_amounts
        )
        self._on_change (
            mode = self.mode.value,
            blur_backend = self.blur_backend.value,
            sigma = self.sigma.value,
            amount = self.amount.value,
            threshold = self.threshold.value,
            threshold_mode = self.threshold_mode.value,
            threshold_units = self.threshold_units.value,
            base_sigma = self.base_sigma.value,
            scale_ratio = self.scale_ratio.value,
            multiscale_preset = self.multiscale_preset.value,
            multiscale_levels = self.multiscale_levels.value,
            multiscale_amounts = multiscale_amounts,
        )
