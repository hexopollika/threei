# Copyright (c) 2026 Sattarov T.N.
# Licensed under the MIT License
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from threei.ui.layer_controls.contrast_scale import (
    DEFAULT_CONTRAST_TICKS,
    contrast_control_scale_t,
    normalized_data_limits,
)


DEFAULT_DENSITY_SAMPLE_LIMIT = 262_144
DEFAULT_DENSITY_QUANTILE_COUNT = 255
DEFAULT_DENSITY_WEIGHT = 0.97
MIN_DENSITY_UNIQUE_VALUES = 3


@dataclass(slots=True, frozen=True)
class contrast_control_state_t:
    enabled: bool
    scale: contrast_control_scale_t | None = None
    ticks: tuple[int, int] | None = None
    limits: tuple[float, float] | None = None


class contrast_control_model_t:
    def __init__(
        self,
        *,
        tick_count: int = DEFAULT_CONTRAST_TICKS,
        density_sample_limit: int = DEFAULT_DENSITY_SAMPLE_LIMIT,
        density_quantile_count: int = DEFAULT_DENSITY_QUANTILE_COUNT,
        density_weight: float = DEFAULT_DENSITY_WEIGHT,
    ):
        self.tick_count = int(tick_count)
        self.density_sample_limit = int(density_sample_limit)
        self.density_quantile_count = int(density_quantile_count)
        self.density_weight = normalized_density_weight(density_weight)

    def state_for_layer(self, layer) -> contrast_control_state_t:
        domain = self.layer_domain(layer)
        scale = self.scale_for_layer(
            layer,
            domain,
        )
        return self.state_for_scale(layer, scale)

    def state_for_scale(
        self,
        layer,
        scale: contrast_control_scale_t | None,
    ) -> contrast_control_state_t:
        if scale is None:
            return contrast_control_state_t(enabled=False)

        limits = self.layer_limits(layer)
        if limits is None:
            limits = (scale.data_min, scale.data_max)
        ticks = scale.ticks_for_limits(limits)
        return contrast_control_state_t(
            enabled=True,
            scale=scale,
            ticks=ticks,
            limits=scale.limits_for_ticks(ticks),
        )

    def scale_for_layer(
        self,
        layer,
        domain: tuple[float, float] | None,
    ) -> contrast_control_scale_t | None:
        scale = None
        if layer is not None:
            try:
                scale = density_scale_for_data(
                    layer.data,
                    domain,
                    tick_count=self.tick_count,
                    sample_limit=self.density_sample_limit,
                    quantile_count=self.density_quantile_count,
                    density_weight=self.density_weight,
                )
            except Exception:
                scale = None
        if scale is not None:
            return scale
        return contrast_control_scale_t.from_limits(
            domain,
            self.tick_count,
        )

    def apply_ticks_to_layer(
        self,
        layer,
        scale: contrast_control_scale_t,
        ticks: tuple[int, int],
    ) -> tuple[float, float] | None:
        if layer is None or scale is None:
            return None
        limits = scale.limits_for_ticks(ticks)
        try:
            layer.contrast_limits = limits
        except Exception:
            return None
        return limits

    def reset_layer_limits(
        self,
        layer,
        scale: contrast_control_scale_t,
    ) -> tuple[float, float] | None:
        return self.apply_ticks_to_layer(
            layer,
            scale,
            (scale.tick_min, scale.tick_max),
        )

    @staticmethod
    def layer_domain(layer) -> tuple[float, float] | None:
        if layer is None:
            return None
        try:
            domain = normalized_data_limits(layer.contrast_limits_range)
        except Exception:
            domain = None
        if domain is not None:
            return domain

        try:
            domain = normalized_data_limits(layer.contrast_limits)
        except Exception:
            domain = None
        if domain is not None:
            return domain

        try:
            return finite_data_limits(layer.data)
        except Exception:
            return None

    @staticmethod
    def layer_limits(layer) -> tuple[float, float] | None:
        if layer is None:
            return None
        try:
            return normalized_data_limits(layer.contrast_limits)
        except Exception:
            return None


def finite_data_limits(data) -> tuple[float, float] | None:
    try:
        values = np.asarray(data)
    except Exception:
        return None
    finite = values[np.isfinite(values)]
    if finite.size == 0:
        return None
    return normalized_data_limits((
        float(np.min(finite)),
        float(np.max(finite)),
    ))


def density_scale_for_data(
    data,
    domain,
    *,
    tick_count: int = DEFAULT_CONTRAST_TICKS,
    sample_limit: int = DEFAULT_DENSITY_SAMPLE_LIMIT,
    quantile_count: int = DEFAULT_DENSITY_QUANTILE_COUNT,
    density_weight: float = DEFAULT_DENSITY_WEIGHT,
) -> contrast_control_scale_t | None:
    normalized_domain = normalized_data_limits(domain)
    if normalized_domain is None:
        return None
    sample = finite_domain_sample(
        data,
        normalized_domain,
        sample_limit,
    )
    if sample is None or sample.size < MIN_DENSITY_UNIQUE_VALUES:
        return None
    if np.unique(sample).size < MIN_DENSITY_UNIQUE_VALUES:
        return None

    resolved_quantile_count = max(3, int(quantile_count))
    quantiles = np.linspace(
        0.0,
        1.0,
        resolved_quantile_count + 2,
        dtype=np.float64,
    )[1:-1]
    values = np.quantile(sample, quantiles)
    control_points = blended_density_control_points(
        quantiles,
        values,
        normalized_domain,
        density_weight=normalized_density_weight(density_weight),
    )
    scale = contrast_control_scale_t.from_points(
        normalized_domain,
        control_points=control_points,
        data_points=tuple(float(value) for value in values),
        tick_count=tick_count,
    )
    if scale is None or len(scale.data_points) <= 2:
        return None
    return scale


def blended_density_control_points(
    quantiles,
    values,
    domain: tuple[float, float],
    *,
    density_weight: float = DEFAULT_DENSITY_WEIGHT,
) -> tuple[float, ...]:
    lo, hi = domain
    span = float(hi) - float(lo)
    if span <= 0.0:
        return tuple(float(value) for value in quantiles)
    resolved_weight = normalized_density_weight(density_weight)
    linear_weight = 1.0 - resolved_weight
    result: list[float] = []
    for quantile, value in zip(quantiles, values, strict=False):
        density_position = float(quantile)
        linear_position = (float(value) - float(lo)) / span
        result.append(
            resolved_weight * density_position
            + linear_weight * max(0.0, min(1.0, linear_position))
        )
    return tuple(result)


def normalized_density_weight(value) -> float:
    try:
        parsed = float(value)
    except Exception:
        parsed = DEFAULT_DENSITY_WEIGHT
    if not np.isfinite(parsed):
        parsed = DEFAULT_DENSITY_WEIGHT
    return max(0.0, min(1.0, parsed))


def finite_domain_sample(
    data,
    domain: tuple[float, float],
    sample_limit: int = DEFAULT_DENSITY_SAMPLE_LIMIT,
) -> np.ndarray | None:
    try:
        values = np.asarray(data)
    except Exception:
        return None
    flat = np.ravel(values)
    if flat.size == 0:
        return None

    try:
        resolved_sample_limit = max(1, int(sample_limit))
    except Exception:
        resolved_sample_limit = DEFAULT_DENSITY_SAMPLE_LIMIT
    if flat.size > resolved_sample_limit:
        step = int(np.ceil(float(flat.size) / float(resolved_sample_limit)))
        flat = flat[::step]

    try:
        sample = np.asarray(flat, dtype=np.float64)
    except Exception:
        return None
    finite = sample[np.isfinite(sample)]
    if finite.size == 0:
        return None

    lo, hi = domain
    finite = finite[(finite >= float(lo)) & (finite <= float(hi))]
    if finite.size == 0:
        return None
    return finite


__all__ = [
    "DEFAULT_DENSITY_QUANTILE_COUNT",
    "DEFAULT_DENSITY_SAMPLE_LIMIT",
    "DEFAULT_DENSITY_WEIGHT",
    "MIN_DENSITY_UNIQUE_VALUES",
    "blended_density_control_points",
    "contrast_control_model_t",
    "contrast_control_state_t",
    "density_scale_for_data",
    "finite_data_limits",
    "finite_domain_sample",
    "normalized_density_weight",
]
