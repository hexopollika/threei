# Copyright (c) 2026 Sattarov T.N.
# Licensed under the MIT License
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

import numpy as np
from threei.processing.dtypes import as_scientific_float_array

from threei.processing.unsharp_mask import (
    apply_unsharp_threshold,
    unsharp_mask,
)
from threei.processing.unsharp_backends import (
    resolve_unsharp_blur_backend,
)
from threei.ui.common.provenance import (
    PROVENANCE_KIND_DATA,
    provenance_pending_step_metadata,
    provenance_step_t,
)
from threei.ui.derived_image.controller import (
    derived_image_widget_controller_t,
)


from threei.ui.filters.unsharp_params import (
    _unsharp_request_params_t,
)
from threei.ui.filters.unsharp_runtime import (
    _gaussian_blur_with_backend,
    _unsharp_blur_cache_t,
    _unsharp_backend_metadata,
    _unsharp_filter_runtime_state_t,
    _unsharp_methods_summary,
)

class unsharp_widget_controller_t (derived_image_widget_controller_t):
    PREVIEW_GAUSSIAN_TRUNCATE = 4.0
    MAX_BLUR_WORKERS = 4

    def __init__ (self, **kwargs):
        super ().__init__ (**kwargs)
        self.filter_state = _unsharp_filter_runtime_state_t ()

    def mark_base_dirty (self):
        with self.state_lock:
            self.filter_state.invalidate_all ()

    def compute_image (
        self,
        request,
        mode: str,
        source_data,
        work_data,
        preview_window,
    ):
        current_base_layer = request ["base_layer"]
        params = _unsharp_request_params_t.from_request (request)
        blur_backend = resolve_unsharp_blur_backend (params.blur_backend)

        base_data = as_scientific_float_array(source_data)
        full_statistics = params.threshold > 0.0 and params.threshold_units == "noise_sigma"
        cache_state = self.filter_state.full
        active_work_data = base_data
        active_preview_window = preview_window
        display_preview_window = preview_window
        full_cache_window = None

        if self._is_windowed_mode (mode):
            if active_preview_window is None:
                active_preview_window = self._preview_window_for (
                    base_data.shape,
                    params.preview_size,
                )
                display_preview_window = active_preview_window
            if active_preview_window is not None:
                display_preview_window = active_preview_window

        if full_statistics and self._is_windowed_mode(mode):
            active_preview_window = None

        with self.state_lock:
            self.filter_state.refresh_base_layer (current_base_layer)

            if self._is_windowed_mode (mode) and active_preview_window is not None:
                if self.filter_state.full.can_reuse_for (
                    base_data,
                    params.required_blur_sigmas (),
                    blur_backend.used,
                ):
                    cache_state = self.filter_state.full
                    full_cache_window = display_preview_window
                    active_preview_window = display_preview_window
                    y0, y1, x0, x1 = display_preview_window
                    active_work_data = base_data [y0:y1, x0:x1]
                else:
                    active_preview_window = self._expanded_preview_window (
                        display_preview_window,
                        base_data.shape,
                        self._preview_halo_for (params),
                    )
                    y0, y1, x0, x1 = active_preview_window
                    active_work_data = base_data [y0:y1, x0:x1]
                    self.filter_state.sync_preview_window (active_preview_window)
                    cache_state = self.filter_state.preview

            if cache_state.base_dirty:
                cache_state.clear ()
                cache_state.base_dirty = False

            if full_cache_window is None:
                cache_state.sync_data (active_work_data, blur_backend.used)

        blurred = self._compute_blurred (
            active_work_data,
            params,
            cache_state,
            source_window = full_cache_window,
            blur_backend = blur_backend.used,
        )

        image = self._compute_unsharp_image (
            active_work_data,
            params,
            blurred,
            cache_state,
            source_window = full_cache_window,
        )
        if (
            self._is_windowed_mode (mode)
            and active_preview_window is not None
            and display_preview_window is not None
            and active_preview_window != display_preview_window
        ):
            image = self._crop_preview_result (
                image,
                active_preview_window,
                display_preview_window,
            )
        if full_statistics and self._is_windowed_mode(mode) and display_preview_window is not None:
            y0, y1, x0, x1 = display_preview_window
            image = image[y0:y1, x0:x1].copy()
        result = {
            "image": image,
            "metadata": provenance_pending_step_metadata (
                provenance_step_t (
                    PROVENANCE_KIND_DATA,
                    stage = "unsharp",
                    method = "unsharp_mask",
                    summary = _unsharp_methods_summary (params),
                    params = params.to_metadata_params (blur_backend),
                )
            ) | _unsharp_backend_metadata (blur_backend),
        }
        if full_statistics:
            result["metadata"]["pipeline_unsharp_noise_scope"] = "full_source"
        return result

    def _is_windowed_mode (self, mode: str) -> bool:
        return str (mode) in {self.PREVIEW_MODE, self.ROI_MODE}

    def _preview_halo_for (self, params: "_unsharp_request_params_t") -> int:
        sigma = max (params.preview_halo_sigma (), 0.0)
        return int (np.ceil (sigma * self.PREVIEW_GAUSSIAN_TRUNCATE))

    @staticmethod
    def _blur_signature_for (params: "_unsharp_request_params_t") -> tuple:
        return params.required_blur_sigmas ()

    def _compute_blurred (
        self,
        image,
        params: "_unsharp_request_params_t",
        cache_state: "_unsharp_blur_cache_t",
        *,
        source_window = None,
        blur_backend = "scipy",
    ):
        required_sigmas = self._blur_signature_for (params)
        if not required_sigmas:
            return {} if params.is_multiscale () else None

        with self.state_lock:
            cached_blurs = cache_state.blurs_for_sigmas (
                required_sigmas,
                source_window = source_window,
            )
        missing_sigmas = tuple (
            sigma
            for sigma in required_sigmas
            if sigma not in cached_blurs
        )
        if missing_sigmas:
            computed_blurs = self._compute_missing_blurs (
                image,
                missing_sigmas,
                blur_backend,
            )
            with self.state_lock:
                cache_state.update_blurs (computed_blurs)
                cached_blurs = cache_state.blurs_for_sigmas (required_sigmas)

        if params.is_multiscale ():
            sigmas = params.multiscale_sigmas ()
            return {
                index: cached_blurs [float (sigmas [index])]
                for index in params.required_multiscale_blur_indices ()
            }
        return cached_blurs [float (params.sigma)]

    @classmethod
    def _compute_missing_blurs (
        cls,
        image,
        sigmas: tuple [float, ...],
        blur_backend = "scipy",
    ) -> dict [float, object]:
        if len (sigmas) <= 1:
            return {
                float (sigma): _gaussian_blur_with_backend (
                    image,
                    sigma,
                    blur_backend,
                )
                for sigma in sigmas
            }

        worker_count = min (len (sigmas), cls.MAX_BLUR_WORKERS)
        with ThreadPoolExecutor (max_workers = worker_count) as executor:
            results = executor.map (
                lambda sigma: _gaussian_blur_with_backend (
                    image,
                    sigma,
                    blur_backend,
                ),
                sigmas,
            )
            return {
                float (sigma): blur
                for sigma, blur in zip (sigmas, results, strict = False)
            }

    def _compute_unsharp_image (
        self,
        image,
        params: "_unsharp_request_params_t",
        blurred,
        cache_state: "_unsharp_blur_cache_t",
        *,
        source_window = None,
    ):
        if params.is_multiscale ():
            bands = self._compute_multiscale_bands (
                image,
                params,
                blurred,
                cache_state,
                source_window,
            )
            detail = np.zeros_like (np.asarray (image))
            for index, amount in enumerate (params.active_multiscale_amounts ()):
                resolved_amount = float (amount)
                if resolved_amount == 0.0:
                    continue
                detail = detail + bands [index] * resolved_amount
            detail = apply_unsharp_threshold (
                detail,
                params.threshold,
                mode = params.threshold_mode,
                units = params.threshold_units,
            )
            return np.asarray (image) + detail
        return unsharp_mask (
            image,
            params.sigma,
            params.amount,
            params.threshold,
            params.threshold_mode,
            params.threshold_units,
            blurred,
        )

    def _compute_multiscale_bands (
        self,
        image,
        params: "_unsharp_request_params_t",
        blurred,
        cache_state: "_unsharp_blur_cache_t",
        source_window = None,
    ) -> dict [int, object]:
        band_keys = params.required_multiscale_band_keys ()
        if not band_keys:
            return {}
        with self.state_lock:
            cached_bands = cache_state.bands_for_keys (
                band_keys.values (),
                source_window = source_window,
            )
        bands: dict [int, object] = {}
        computed_bands = {}
        for index, key in band_keys.items ():
            if key in cached_bands:
                bands [index] = cached_bands [key]
                continue
            if index == 0:
                band = np.asarray (image) - np.asarray (blurred [0])
            else:
                band = np.asarray (blurred [index - 1]) - np.asarray (blurred [index])
            bands [index] = band
            computed_bands [key] = band
        if computed_bands and source_window is None:
            with self.state_lock:
                cache_state.update_bands (computed_bands)
        return bands

    def _expanded_preview_window (self, preview_window, shape, halo: int):
        if preview_window is None or len (shape) < 2:
            return preview_window
        if int (halo) <= 0:
            return preview_window
        image_h = int (shape [0])
        image_w = int (shape [1])
        y0, y1, x0, x1 = [int (value) for value in preview_window]
        return (
            max (0, y0 - int (halo)),
            min (image_h, y1 + int (halo)),
            max (0, x0 - int (halo)),
            min (image_w, x1 + int (halo)),
        )

    def _crop_preview_result (self, image, active_preview_window, display_preview_window):
        active_y0, _active_y1, active_x0, _active_x1 = active_preview_window
        display_y0, display_y1, display_x0, display_x1 = display_preview_window
        y0 = int (display_y0) - int (active_y0)
        y1 = int (display_y1) - int (active_y0)
        x0 = int (display_x0) - int (active_x0)
        x1 = int (display_x1) - int (active_x0)
        return image [y0:y1, x0:x1]
