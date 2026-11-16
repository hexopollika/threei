# Copyright (c) 2026 Sattarov T.N.
# Licensed under the MIT License
from __future__ import annotations



from threei.processing.unsharp_mask import (
    MULTISCALE_UNSHARP_MIN_LEVELS,
    UNSHARP_THRESHOLD_MODE_HARD,
    UNSHARP_THRESHOLD_UNITS_DATA,
    normalized_multiscale_levels,
)
from threei.ui.derived_image.panel import derived_image_panel_base_t


from threei.ui.filters.unsharp_controller import unsharp_widget_controller_t
from threei.ui.filters.unsharp_params import (
    MULTISCALE_PRESET_BALANCED,
    _DEFAULT_MULTISCALE_AMOUNTS,
    _normalized_multiscale_amounts,
    _normalized_unsharp_mode,
    _unsharp_request_params_t,
)
from threei.ui.filters.unsharp_widgets import unsharp_panel_widgets_t

class unsharp_panel_controller_t:
    def __init__ (self, *, submit_with_preview_size):
        self._submit_with_preview_size = submit_with_preview_size
        self._widget = None

    def create_widget (self):
        self._widget = unsharp_panel_widgets_t.create (self.on_widget_changed)
        self._widget._pipeline_panel_controller = self
        self._widget._pipeline_submit_current = self.submit_current
        return self._widget

    def submit_current (self):
        panel_widgets = getattr (self._widget, "_unsharp_panel_widgets", None)
        submit_current = getattr (panel_widgets, "submit_current", None)
        if callable (submit_current):
            submit_current ()

    def on_widget_changed (
        self,
        mode = "single",
        sigma = 1.0,
        amount = 1.0,
        threshold = 0.0,
        threshold_mode = UNSHARP_THRESHOLD_MODE_HARD,
        threshold_units = UNSHARP_THRESHOLD_UNITS_DATA,
        blur_backend = "opencv",
        base_sigma = 1.0,
        scale_ratio = 2.0,
        multiscale_preset = MULTISCALE_PRESET_BALANCED,
        multiscale_levels = MULTISCALE_UNSHARP_MIN_LEVELS,
        multiscale_amounts = _DEFAULT_MULTISCALE_AMOUNTS,
    ):
        resolved_amounts = _normalized_multiscale_amounts (multiscale_amounts)
        params = _unsharp_request_params_t (
            sigma = float (sigma),
            amount = float (amount),
            threshold = float (threshold),
            preview_size = 0,
            blur_backend = str (blur_backend),
            threshold_mode = str (threshold_mode),
            threshold_units = str (threshold_units),
            mode = _normalized_unsharp_mode (mode),
            base_sigma = float (base_sigma),
            scale_ratio = float (scale_ratio),
            multiscale_preset = str (multiscale_preset),
            multiscale_levels = normalized_multiscale_levels (multiscale_levels),
            multiscale_amounts = resolved_amounts,
        )
        self._submit_with_preview_size (params.to_payload ())


class unsharp_filter_panel_t (derived_image_panel_base_t):
    controller_cls = unsharp_widget_controller_t
    output_suffix = "unsharp mask"

    def build_widget (self):
        panel_controller = unsharp_panel_controller_t (
            submit_with_preview_size = self.submit_with_preview_size,
        )
        return panel_controller.create_widget ()
