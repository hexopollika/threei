# Copyright (c) 2026 Sattarov T.N.
# Licensed under the MIT License
from __future__ import annotations

import numpy as np

from threei.ui.derived_image.contracts import derived_image_contrast_context_t
from threei.ui.derived_image.contrast import (
    derived_image_contrast_policy_t,
    quantized_contrast_limits_range,
)
from threei.ui.derived_image.controller import derived_image_widget_controller_t
from threei.ui.layers import image_layer_adapter_t
from threei.ui.layers.metadata_policy import derived_image_metadata_from_source
from threei.ui.layers.napari_layer_guard import napari_layer_insert_guard_t


class result_domain_widget_controller_t (derived_image_widget_controller_t):
    def _apply_windowed_result (self, result, source_adapter) -> bool:
        mode = str (result.mode)
        preview_window = result.preview_window
        if mode not in {self.PREVIEW_MODE, self.ROI_MODE} or preview_window is None:
            return False
        if not source_adapter.is_valid:
            return True
        source_data = source_adapter.data_array ()
        if source_data is None:
            return True
        normalized_window = image_layer_adapter_t._normalized_preview_window (
            preview_window,
            np.asarray (source_data).shape,
        )
        if normalized_window is None:
            return False

        contrast_limits = result.get ("contrast_limits")
        canvas = self._result_domain_window_canvas (
            np.asarray (source_data),
            np.asarray (result.image),
            normalized_window,
            contrast_limits,
        )
        if canvas is None:
            return False

        created = False
        if self.output_name in self.viewer.layers:
            out_layer = self.viewer.layers [self.output_name]
            out_layer.data = canvas
        else:
            add_kwargs = source_adapter.build_add_image_kwargs (
                name = self.output_name,
                contrast_limits = None,
            )
            with napari_layer_insert_guard_t (self.viewer):
                out_layer = self.viewer.add_image (canvas, **add_kwargs)
            created = True
            with self.state_lock:
                self.runtime_state.output_layer_created_from_windowed_result = True

        source_adapter.copy_transform_to (out_layer)
        source_metadata = derived_image_metadata_from_source (source_adapter)
        if created or not isinstance (getattr (out_layer, "metadata", None), dict):
            out_layer.metadata = source_metadata
        self._apply_result_metadata (out_layer, result, source_metadata)
        self._apply_result_domain_controls (out_layer, result)
        self.on_output_layer (out_layer)
        return True

    @staticmethod
    def _result_domain_window_canvas (
        source_data: np.ndarray,
        result_image: np.ndarray,
        preview_window: tuple [int, int, int, int],
        contrast_limits,
    ) -> np.ndarray | None:
        source_shape = tuple (np.asarray (source_data).shape)
        if len (source_shape) != 2:
            return None
        result_array = np.asarray (result_image)
        canvas = np.zeros (source_shape, dtype = result_array.dtype)
        if not image_layer_adapter_t._apply_preview_window (
            canvas,
            result_array,
            preview_window,
            contrast_limits,
        ):
            return None
        return canvas

    def result_contrast_neutral (self, result) -> float:
        try:
            neutral = float (result.get ("contrast_limits_neutral", 0.0))
        except Exception:
            neutral = 0.0
        if not np.isfinite (neutral):
            return 0.0
        return neutral

    def result_contrast_limits_range (self, result):
        explicit_range = result.get ("contrast_limits_range")
        if explicit_range is not None:
            return explicit_range
        contrast_limits = self.result_contrast_limits_range_seed (result)
        control_range = quantized_contrast_limits_range (
            contrast_limits,
            neutral = self.result_contrast_neutral (result),
        )
        if control_range is not None:
            return control_range
        return None

    def result_contrast_limits_range_seed (self, result):
        explicit_seed = result.get ("contrast_limits_range_seed")
        if explicit_seed is not None:
            return explicit_seed
        return self.result_contrast_limits (result, None)

    def result_contrast_limits (self, result, result_range):
        del result_range
        return result.get ("contrast_limits")

    def _after_output_layer_update (self, out_layer, result, mode: str) -> None:
        del mode
        self._apply_result_domain_controls (out_layer, result)

    def _initialize_full_result_contrast_controls (
        self,
        out_layer,
        contrast_policy: derived_image_contrast_policy_t,
        contrast_context: derived_image_contrast_context_t,
    ) -> None:
        del contrast_policy
        self._apply_result_domain_controls (out_layer, contrast_context.result)

    def _apply_result_domain_controls (self, out_layer, result) -> None:
        result_range = self.result_contrast_limits_range (result)
        if result_range is not None:
            self._apply_contrast_limits_range (out_layer, result_range)

        contrast_limits = self.result_contrast_limits (result, result_range)
        if contrast_limits is None:
            return
        if result_range is not None:
            contrast_limits = self._clamp_limits_to_range (
                contrast_limits,
                result_range,
            )
        self._apply_contrast_limits (out_layer, contrast_limits)

    def _clamp_limits_to_range (self, contrast_limits, result_range):
        limits = self._normalized_contrast_limits (contrast_limits)
        domain = self._normalized_contrast_limits (result_range)
        if limits is None or domain is None:
            return contrast_limits
        lo = max (float (domain [0]), min (float (domain [1]), float (limits [0])))
        hi = max (float (domain [0]), min (float (domain [1]), float (limits [1])))
        if hi <= lo:
            return domain
        return (lo, hi)
