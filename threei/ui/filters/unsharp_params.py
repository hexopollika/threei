# Copyright (c) 2026 Sattarov T.N.
# Licensed under the MIT License
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from threei.processing.unsharp_mask import (
    MULTISCALE_UNSHARP_MAX_LEVELS,
    MULTISCALE_UNSHARP_MIN_LEVELS,
    multiscale_level_amounts,
    multiscale_required_blur_indices,
    multiscale_sigmas,
    normalized_unsharp_threshold_mode,
    normalized_unsharp_threshold_units,
    UNSHARP_THRESHOLD_MODE_HARD,
    UNSHARP_THRESHOLD_UNITS_DATA,
    normalized_multiscale_levels,
)
from threei.processing.unsharp_backends import (
    normalized_unsharp_blur_backend,
)


MULTISCALE_PRESET_CUSTOM = "custom"
MULTISCALE_PRESET_BALANCED = "balanced"
MULTISCALE_PRESET_FINE_DETAIL = "fine_detail"
MULTISCALE_PRESET_COMA_TAIL = "coma_tail"
MULTISCALE_PRESET_LARGE_SCALE = "large_scale"

_MULTISCALE_PRESET_AMOUNTS = {
    MULTISCALE_PRESET_BALANCED: (
        1.0,
        0.5,
        0.25,
        0.0,
        0.0,
        0.0,
        0.0,
        0.0,
    ),
    MULTISCALE_PRESET_FINE_DETAIL: (
        1.4,
        0.6,
        0.0,
        0.0,
        0.0,
        0.0,
        0.0,
        0.0,
    ),
    MULTISCALE_PRESET_COMA_TAIL: (
        0.7,
        0.9,
        0.6,
        0.35,
        0.0,
        0.0,
        0.0,
        0.0,
    ),
    MULTISCALE_PRESET_LARGE_SCALE: (
        0.2,
        0.45,
        0.8,
        0.65,
        0.35,
        0.0,
        0.0,
        0.0,
    ),
}

_DEFAULT_MULTISCALE_AMOUNTS = _MULTISCALE_PRESET_AMOUNTS[MULTISCALE_PRESET_BALANCED]

_MULTISCALE_PRESET_CHOICES = [
    ("balanced", MULTISCALE_PRESET_BALANCED),
    ("fine detail", MULTISCALE_PRESET_FINE_DETAIL),
    ("coma/tail", MULTISCALE_PRESET_COMA_TAIL),
    ("large scale", MULTISCALE_PRESET_LARGE_SCALE),
    ("custom", MULTISCALE_PRESET_CUSTOM),
]

_MULTISCALE_PRESET_ALIASES = {
    "balanced": MULTISCALE_PRESET_BALANCED,
    "default": MULTISCALE_PRESET_BALANCED,
    "fine": MULTISCALE_PRESET_FINE_DETAIL,
    "fine_detail": MULTISCALE_PRESET_FINE_DETAIL,
    "finedetail": MULTISCALE_PRESET_FINE_DETAIL,
    "coma": MULTISCALE_PRESET_COMA_TAIL,
    "tail": MULTISCALE_PRESET_COMA_TAIL,
    "coma_tail": MULTISCALE_PRESET_COMA_TAIL,
    "comatail": MULTISCALE_PRESET_COMA_TAIL,
    "large": MULTISCALE_PRESET_LARGE_SCALE,
    "large_scale": MULTISCALE_PRESET_LARGE_SCALE,
    "largescale": MULTISCALE_PRESET_LARGE_SCALE,
    "custom": MULTISCALE_PRESET_CUSTOM,
    "manual": MULTISCALE_PRESET_CUSTOM,
}

@dataclass (slots = True, frozen = True)
class _unsharp_request_params_t:
    sigma: float
    amount: float
    threshold: float
    preview_size: int
    blur_backend: str = "opencv"
    threshold_mode: str = UNSHARP_THRESHOLD_MODE_HARD
    threshold_units: str = UNSHARP_THRESHOLD_UNITS_DATA
    mode: str = "single"
    base_sigma: float = 1.0
    scale_ratio: float = 2.0
    multiscale_levels: int = MULTISCALE_UNSHARP_MIN_LEVELS
    multiscale_amounts: tuple [float, ...] = _DEFAULT_MULTISCALE_AMOUNTS
    multiscale_preset: str = MULTISCALE_PRESET_BALANCED

    def __post_init__ (self) -> None:
        amounts = _normalized_multiscale_amounts (
            self.multiscale_amounts,
        )
        object.__setattr__ (self, "sigma", _nonnegative_float (self.sigma, 1.0))
        object.__setattr__ (self, "amount", _nonnegative_float (self.amount, 1.0))
        object.__setattr__ (
            self,
            "threshold",
            _nonnegative_float (self.threshold, 0.0),
        )
        object.__setattr__ (self, "preview_size", int (self.preview_size))
        object.__setattr__ (
            self,
            "blur_backend",
            normalized_unsharp_blur_backend (self.blur_backend),
        )
        object.__setattr__ (
            self,
            "threshold_mode",
            normalized_unsharp_threshold_mode (self.threshold_mode),
        )
        object.__setattr__ (
            self,
            "threshold_units",
            normalized_unsharp_threshold_units (self.threshold_units),
        )
        object.__setattr__ (
            self,
            "mode",
            _normalized_unsharp_mode (self.mode),
        )
        object.__setattr__ (
            self,
            "multiscale_preset",
            _normalized_multiscale_preset (self.multiscale_preset),
        )
        object.__setattr__ (
            self,
            "base_sigma",
            _nonnegative_float (self.base_sigma, 1.0),
        )
        object.__setattr__ (
            self,
            "scale_ratio",
            max (1.0, _nonnegative_float (self.scale_ratio, 2.0)),
        )
        object.__setattr__ (
            self,
            "multiscale_levels",
            normalized_multiscale_levels (self.multiscale_levels),
        )
        object.__setattr__ (self, "multiscale_amounts", amounts)

    @classmethod
    def from_request (cls, request) -> "_unsharp_request_params_t":
        multiscale_levels = normalized_multiscale_levels (
            request.get (
                "multiscale_levels",
                request.get ("levels", MULTISCALE_UNSHARP_MIN_LEVELS),
            )
        )
        multiscale_amounts = _multiscale_amounts_from_request (request)
        return cls (
            sigma = _nonnegative_float (request ["sigma"], 1.0),
            amount = _nonnegative_float (request ["amount"], 1.0),
            threshold = _nonnegative_float (request.get ("threshold", 0.0), 0.0),
            preview_size = int (request ["preview_size"]),
            blur_backend = request.get ("blur_backend", "opencv"),
            threshold_mode = request.get (
                "threshold_mode",
                UNSHARP_THRESHOLD_MODE_HARD,
            ),
            threshold_units = request.get (
                "threshold_units",
                UNSHARP_THRESHOLD_UNITS_DATA,
            ),
            mode = _normalized_unsharp_mode (request.get ("mode", "single")),
            multiscale_preset = request.get (
                "multiscale_preset",
                MULTISCALE_PRESET_BALANCED,
            ),
            base_sigma = _nonnegative_float (
                request.get ("base_sigma", request.get ("sigma", 1.0)),
                1.0,
            ),
            scale_ratio = max (
                1.0,
                _nonnegative_float (request.get ("scale_ratio", 2.0), 2.0),
            ),
            multiscale_levels = multiscale_levels,
            multiscale_amounts = multiscale_amounts,
        )

    def to_payload (self) -> dict:
        multiscale_amounts = self.normalized_multiscale_amounts ()
        return {
            "mode": str (self.mode),
            "sigma": float (self.sigma),
            "amount": float (self.amount),
            "threshold": float (self.threshold),
            "blur_backend": str (self.blur_backend),
            "threshold_mode": str (self.threshold_mode),
            "threshold_units": str (self.threshold_units),
            "multiscale_preset": str (self.multiscale_preset),
            "base_sigma": float (self.base_sigma),
            "scale_ratio": float (self.scale_ratio),
            "multiscale_levels": int (
                normalized_multiscale_levels (self.multiscale_levels)
            ),
            "multiscale_amounts": multiscale_amounts,
        }

    def to_metadata_params (self, blur_backend = None) -> dict:
        payload = self.to_payload ()
        if blur_backend is not None:
            payload ["blur_backend_requested"] = str (blur_backend.requested)
            payload ["blur_backend_used"] = str (blur_backend.used)
            if blur_backend.fallback_reason:
                payload ["blur_backend_fallback"] = str (
                    blur_backend.fallback_reason
                )
        if not self.is_multiscale ():
            for key in (
                "base_sigma",
                "scale_ratio",
                "multiscale_levels",
                "multiscale_amounts",
                "multiscale_preset",
            ):
                payload.pop (key, None)
        else:
            payload ["multiscale_amounts"] = self.active_multiscale_amounts ()
        return payload

    def is_multiscale (self) -> bool:
        return str (self.mode) == "multiscale"

    def multiscale_sigmas (self) -> tuple [float, ...]:
        return multiscale_sigmas (
            self.base_sigma,
            self.scale_ratio,
            levels = self.multiscale_levels,
        )

    def normalized_multiscale_amounts (self) -> tuple [float, ...]:
        return self.multiscale_amounts

    def active_multiscale_amounts (self) -> tuple [float, ...]:
        level_count = normalized_multiscale_levels (self.multiscale_levels)
        return self.normalized_multiscale_amounts () [:level_count]

    def required_multiscale_blur_indices (self) -> tuple [int, ...]:
        if not self.is_multiscale ():
            return ()
        return multiscale_required_blur_indices (
            self.multiscale_levels,
            level_amounts = self.active_multiscale_amounts (),
        )

    def required_multiscale_band_keys (self) -> dict [int, tuple]:
        if not self.is_multiscale ():
            return {}
        sigmas = self.multiscale_sigmas ()
        keys = {}
        for index, amount in enumerate (self.active_multiscale_amounts ()):
            if float (amount) == 0.0:
                continue
            if index == 0:
                keys [index] = (index, float (sigmas [0]))
            else:
                keys [index] = (
                    index,
                    float (sigmas [index - 1]),
                    float (sigmas [index]),
                )
        return keys

    def required_blur_sigmas (self) -> tuple [float, ...]:
        if not self.is_multiscale ():
            if float (self.amount) <= 0.0:
                return ()
            return (float (self.sigma),)

        sigmas = self.multiscale_sigmas ()
        required = []
        seen = set ()
        for index in self.required_multiscale_blur_indices ():
            sigma = float (sigmas [index])
            if sigma in seen:
                continue
            seen.add (sigma)
            required.append (sigma)
        return tuple (required)

    def preview_halo_sigma (self) -> float:
        sigmas = self.required_blur_sigmas ()
        if not sigmas:
            return 0.0
        return max (sigmas)


def _normalized_unsharp_mode (mode) -> str:
    value = str (mode or "").strip ().lower ().replace ("-", "_").replace (" ", "_")
    if value in {"multi", "multiscale", "multi_scale"}:
        return "multiscale"
    return "single"


def _normalized_multiscale_preset (preset) -> str:
    value = str (preset or "").strip ().lower ().replace ("-", "_").replace (" ", "_")
    return _MULTISCALE_PRESET_ALIASES.get (value, MULTISCALE_PRESET_BALANCED)


def _normalized_multiscale_amounts (
    values,
) -> tuple [float, ...]:
    amounts = multiscale_level_amounts (
        MULTISCALE_UNSHARP_MAX_LEVELS,
        values,
    )
    return tuple (_nonnegative_float (amount, 0.0) for amount in amounts)


def _multiscale_amounts_from_request (request) -> tuple [float, ...]:
    amounts = request.get ("multiscale_amounts", request.get ("level_amounts", None))
    if amounts is not None:
        return _normalized_multiscale_amounts (amounts)

    legacy_amounts = (
        request.get ("fine_amount", request.get ("amount", 1.0)),
        request.get ("mid_amount", 0.5),
        request.get ("coarse_amount", 0.25),
    )
    return _normalized_multiscale_amounts (legacy_amounts)


def _nonnegative_float (value, default: float = 0.0) -> float:
    try:
        resolved = float (value)
    except (TypeError, ValueError):
        resolved = float (default)
    if not np.isfinite (resolved):
        resolved = float (default)
    return max (0.0, resolved)


def _window_slice (image, source_window):
    if source_window is None:
        return image
    y0, y1, x0, x1 = [int (value) for value in source_window]
    return np.asarray (image) [y0:y1, x0:x1]
