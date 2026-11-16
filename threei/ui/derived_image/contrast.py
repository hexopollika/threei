# Copyright (c) 2026 Sattarov T.N.
# Licensed under the MIT License
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from threei.ui.derived_image.contracts import derived_image_contrast_context_t


class derived_image_contrast_policy_t:
    def contrast_limits_range_for_new (self, context: derived_image_contrast_context_t):
        return None

    def contrast_limits_range_for_update (self, context: derived_image_contrast_context_t):
        return None

    def contrast_limits_for_new (self, context: derived_image_contrast_context_t):
        return None

    def contrast_limits_for_update (self, context: derived_image_contrast_context_t):
        return None


class source_layer_contrast_policy_t (derived_image_contrast_policy_t):
    def contrast_limits_range_for_new (self, context: derived_image_contrast_context_t):
        return finite_contrast_limits (context.image)

    def contrast_limits_for_new (self, context: derived_image_contrast_context_t):
        target_range = self.contrast_limits_range_for_new (context)
        if target_range is None:
            return None
        source_range = source_contrast_limits_range (context.source_layer)
        source_limits = source_contrast_limits (context.source_layer)
        remapped = remap_contrast_limit_positions (
            source_limits,
            source_range,
            target_range,
        )
        if remapped is not None:
            return remapped
        return target_range


@dataclass (slots = True, frozen = True)
class fixed_contrast_policy_t (derived_image_contrast_policy_t):
    contrast_limits: tuple [float, float]

    def contrast_limits_range_for_new (self, context: derived_image_contrast_context_t):
        del context
        return self.contrast_limits

    def contrast_limits_for_new (self, context: derived_image_contrast_context_t):
        del context
        return self.contrast_limits

    def contrast_limits_for_update (self, context: derived_image_contrast_context_t):
        del context
        return self.contrast_limits


def normalized_contrast_limits (contrast_limits):
    if not isinstance (contrast_limits, (tuple, list, np.ndarray)):
        return None
    if len (contrast_limits) < 2:
        return None
    try:
        lo = float (contrast_limits [0])
        hi = float (contrast_limits [1])
    except Exception:
        return None
    if not np.isfinite (lo) or not np.isfinite (hi):
        return None
    if hi < lo:
        lo, hi = hi, lo
    if hi == lo:
        hi = lo + 1e-9
    return (lo, hi)


def finite_contrast_limits (image):
    try:
        values = np.asarray (image)
    except Exception:
        return None
    finite = values [np.isfinite (values)]
    if finite.size == 0:
        return None
    return normalized_contrast_limits ((
        float (np.min (finite)),
        float (np.max (finite)),
    ))


def quantized_contrast_limits_range (
    contrast_limits,
    *,
    neutral: float = 0.0,
    target_ticks: int = 1000,
    range_radius_factor: float = 2.0,
):
    limits = normalized_contrast_limits (contrast_limits)
    if limits is None:
        return None
    try:
        neutral_value = float (neutral)
    except Exception:
        return None
    if not np.isfinite (neutral_value):
        return None

    radius = max (
        abs (float (limits [0]) - neutral_value),
        abs (float (limits [1]) - neutral_value),
        1.0e-12,
    )
    tick_count = max (1, int (target_ticks))
    tick_step = _nice_contrast_tick_step (radius / float (tick_count))
    if tick_step is None:
        return None
    control_radius = float (tick_step) * float (tick_count)
    control_radius *= max (1.0, float (range_radius_factor))
    if not np.isfinite (control_radius) or control_radius <= 0.0:
        return None
    return normalized_contrast_limits ((
        neutral_value - control_radius,
        neutral_value + control_radius,
    ))


def _nice_contrast_tick_step (raw_step: float) -> float | None:
    if not np.isfinite (raw_step) or raw_step <= 0.0:
        return None
    exponent = np.floor (np.log10 (raw_step))
    base = 10.0 ** float (exponent)
    scaled = float (raw_step) / base
    for factor in (1.0, 2.0, 2.5, 5.0, 10.0):
        if scaled <= factor:
            return float (factor) * base
    return 10.0 * base


def source_contrast_limits (source_layer):
    try:
        return normalized_contrast_limits (source_layer.contrast_limits)
    except Exception:
        return None


def source_contrast_limits_range (source_layer):
    try:
        limits_range = normalized_contrast_limits (source_layer.contrast_limits_range)
    except Exception:
        limits_range = None
    if limits_range is not None:
        return limits_range
    try:
        return finite_contrast_limits (source_layer.data)
    except Exception:
        return None


def remap_contrast_limit_positions (
    source_limits,
    source_range,
    target_range,
):
    source_limits = normalized_contrast_limits (source_limits)
    source_range = normalized_contrast_limits (source_range)
    target_range = normalized_contrast_limits (target_range)
    if source_limits is None or source_range is None or target_range is None:
        return None

    source_lo, source_hi = source_range
    target_lo, target_hi = target_range
    source_span = source_hi - source_lo
    target_span = target_hi - target_lo
    if source_span <= 0.0 or target_span <= 0.0:
        return None

    def remap (value):
        fraction = (float (value) - source_lo) / source_span
        fraction = max (0.0, min (1.0, fraction))
        return target_lo + target_span * fraction

    return normalized_contrast_limits ((
        remap (source_limits [0]),
        remap (source_limits [1]),
    ))
