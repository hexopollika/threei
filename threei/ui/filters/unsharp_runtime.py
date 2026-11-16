# Copyright (c) 2026 Sattarov T.N.
# Licensed under the MIT License
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from threei.processing.unsharp_mask import (
    gaussian_blur,
    UNSHARP_THRESHOLD_MODE_SOFT,
    UNSHARP_THRESHOLD_UNITS_NOISE_SIGMA,
)


from threei.ui.filters.unsharp_params import _unsharp_request_params_t, _window_slice

def _unsharp_methods_summary (params: "_unsharp_request_params_t") -> str:
    if params.is_multiscale ():
        amounts = "/".join (
            f"{float (amount):g}"
            for amount in params.active_multiscale_amounts ()
        )
        parts = [
            f"levels={int (params.multiscale_levels)}",
            f"base_sigma={float (params.base_sigma):g}",
            f"ratio={float (params.scale_ratio):g}",
            f"amounts={amounts}",
        ]
        if float (params.threshold) > 0.0:
            parts.append (_threshold_summary (params))
        return f"Unsharp multiscale ({', '.join (parts)})"

    parts = [
        f"sigma={float (params.sigma):g}",
        f"amount={float (params.amount):g}",
    ]
    if float (params.threshold) > 0.0:
        parts.append (_threshold_summary (params))
    return f"Unsharp ({', '.join (parts)})"


def _threshold_summary (params: "_unsharp_request_params_t") -> str:
    suffix = ""
    if params.threshold_units == UNSHARP_THRESHOLD_UNITS_NOISE_SIGMA:
        suffix = " sigma"
    if params.threshold_mode == UNSHARP_THRESHOLD_MODE_SOFT:
        return f"soft threshold={float (params.threshold):g}{suffix}"
    return f"threshold={float (params.threshold):g}{suffix}"


def _unsharp_backend_metadata (blur_backend) -> dict:
    metadata = {
        "pipeline_unsharp_blur_backend_requested": str (blur_backend.requested),
        "pipeline_unsharp_blur_backend_used": str (blur_backend.used),
    }
    if blur_backend.fallback_reason:
        metadata ["pipeline_unsharp_blur_backend_fallback"] = str (
            blur_backend.fallback_reason
        )
    return metadata


def _gaussian_blur_with_backend (image, sigma, blur_backend):
    try:
        return gaussian_blur (image, sigma, backend = blur_backend)
    except TypeError:
        return gaussian_blur (image, sigma)


@dataclass (slots = True)
class _unsharp_blur_cache_t:
    base_dirty: bool = True
    blurs_by_sigma: dict [float, object] = field (default_factory = dict)
    bands_by_level_key: dict [tuple, object] = field (default_factory = dict)
    data_signature: tuple | None = None

    def clear (self) -> None:
        self.blurs_by_sigma.clear ()
        self.bands_by_level_key.clear ()
        self.data_signature = None

    def invalidate (self) -> None:
        self.base_dirty = True
        self.clear ()

    def sync_data (self, image, blur_backend = "scipy") -> None:
        signature = self.signature_for (image, blur_backend)
        if self.data_signature == signature:
            return
        self.clear ()
        self.data_signature = signature

    @staticmethod
    def signature_for (image, blur_backend = "scipy") -> tuple:
        image_arr = np.asarray (image)
        return (
            tuple (int (value) for value in image_arr.shape),
            str (image_arr.dtype),
            str (blur_backend),
        )

    def can_reuse_for (
        self,
        image,
        sigmas: tuple [float, ...],
        blur_backend = "scipy",
    ) -> bool:
        if self.base_dirty:
            return False
        if self.data_signature != self.signature_for (image, blur_backend):
            return False
        return all (float (sigma) in self.blurs_by_sigma for sigma in sigmas)

    def blurs_for_sigmas (
        self,
        sigmas: tuple [float, ...],
        *,
        source_window = None,
    ) -> dict [float, object]:
        return {
            float (sigma): _window_slice (
                self.blurs_by_sigma [float (sigma)],
                source_window,
            )
            for sigma in sigmas
            if float (sigma) in self.blurs_by_sigma
        }

    def update_blurs (self, blurs: dict [float, object]) -> None:
        for sigma, blur in blurs.items ():
            self.blurs_by_sigma [float (sigma)] = blur
        self.bands_by_level_key.clear ()

    def bands_for_keys (
        self,
        keys,
        *,
        source_window = None,
    ) -> dict [tuple, object]:
        return {
            tuple (key): _window_slice (
                self.bands_by_level_key [tuple (key)],
                source_window,
            )
            for key in keys
            if tuple (key) in self.bands_by_level_key
        }

    def update_bands (self, bands: dict [tuple, object]) -> None:
        for key, band in bands.items ():
            self.bands_by_level_key [tuple (key)] = band


@dataclass (slots = True)
class _unsharp_filter_runtime_state_t:
    base_layer: object | None = None
    full: _unsharp_blur_cache_t = field (default_factory = _unsharp_blur_cache_t)
    preview: _unsharp_blur_cache_t = field (default_factory = _unsharp_blur_cache_t)
    preview_window: tuple [int, int, int, int] | None = None

    def invalidate_all (self) -> None:
        self.full.invalidate ()
        self.preview.invalidate ()
        self.preview_window = None

    def refresh_base_layer (self, base_layer: object) -> None:
        if self.base_layer is base_layer:
            return
        self.base_layer = base_layer
        self.invalidate_all ()

    def sync_preview_window (self, preview_window: tuple [int, int, int, int]) -> None:
        if self.preview_window == preview_window:
            return
        self.preview_window = preview_window
        self.preview.invalidate ()
