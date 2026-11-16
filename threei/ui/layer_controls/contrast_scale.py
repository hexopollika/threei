# Copyright (c) 2026 Sattarov T.N.
# Licensed under the MIT License
from __future__ import annotations

from bisect import bisect_right
from dataclasses import dataclass
from math import isfinite


DEFAULT_CONTRAST_TICKS = 100_000
MIN_CONTRAST_TICKS = 1_000
MAX_CONTRAST_TICKS = 1_000_000


@dataclass(slots=True, frozen=True)
class contrast_control_scale_t:
    data_min: float
    data_max: float
    tick_count: int = DEFAULT_CONTRAST_TICKS
    control_points: tuple[float, ...] = ()
    data_points: tuple[float, ...] = ()

    @classmethod
    def from_limits(
        cls,
        limits,
        tick_count: int = DEFAULT_CONTRAST_TICKS,
    ) -> "contrast_control_scale_t | None":
        domain = normalized_data_limits(limits)
        if domain is None:
            return None
        return cls(
            data_min=float(domain[0]),
            data_max=float(domain[1]),
            tick_count=normalized_tick_count(tick_count),
            control_points=(0.0, 1.0),
            data_points=(float(domain[0]), float(domain[1])),
        )

    @classmethod
    def from_points(
        cls,
        limits,
        *,
        control_points,
        data_points,
        tick_count: int = DEFAULT_CONTRAST_TICKS,
    ) -> "contrast_control_scale_t | None":
        domain = normalized_data_limits(limits)
        anchors = normalized_scale_points(
            control_points,
            data_points,
            domain,
        )
        if domain is None or anchors is None:
            return cls.from_limits(limits, tick_count)
        return cls(
            data_min=float(domain[0]),
            data_max=float(domain[1]),
            tick_count=normalized_tick_count(tick_count),
            control_points=anchors[0],
            data_points=anchors[1],
        )

    @property
    def tick_min(self) -> int:
        return 0

    @property
    def tick_max(self) -> int:
        return int(self.tick_count)

    @property
    def data_span(self) -> float:
        return float(self.data_max) - float(self.data_min)

    def data_for_tick(self, tick) -> float:
        normalized_tick = self.normalized_tick(tick)
        if self.tick_count <= 0:
            return float(self.data_min)
        t = float(normalized_tick) / float(self.tick_count)
        return interpolate_monotonic(
            t,
            self._control_points(),
            self._data_points(),
        )

    def tick_for_data(self, value) -> int:
        try:
            data_value = float(value)
        except Exception:
            data_value = float(self.data_min)
        if not isfinite(data_value):
            data_value = float(self.data_min)
        if self.data_span <= 0.0:
            return self.tick_min
        t = interpolate_monotonic(
            data_value,
            self._data_points(),
            self._control_points(),
        )
        return self.normalized_tick(round(t * float(self.tick_count)))

    def ticks_for_limits(self, limits) -> tuple[int, int]:
        normalized = normalized_data_limits(limits)
        if normalized is None:
            return (self.tick_min, self.tick_max)
        lo = self.tick_for_data(normalized[0])
        hi = self.tick_for_data(normalized[1])
        if hi <= lo:
            hi = min(self.tick_max, lo + 1)
            lo = max(self.tick_min, min(lo, hi - 1))
        return (lo, hi)

    def limits_for_ticks(self, ticks) -> tuple[float, float]:
        try:
            if len(ticks) < 2:
                return (float(self.data_min), float(self.data_max))
            raw_lo = ticks[0]
            raw_hi = ticks[1]
        except Exception:
            return (float(self.data_min), float(self.data_max))
        lo = self.normalized_tick(raw_lo)
        hi = self.normalized_tick(raw_hi)
        if hi <= lo:
            hi = min(self.tick_max, lo + 1)
            lo = max(self.tick_min, min(lo, hi - 1))
        return (
            self.data_for_tick(lo),
            self.data_for_tick(hi),
        )

    def normalized_tick(self, tick) -> int:
        try:
            parsed = int(round(float(tick)))
        except Exception:
            parsed = self.tick_min
        return max(self.tick_min, min(self.tick_max, parsed))

    def _control_points(self) -> tuple[float, ...]:
        if len(self.control_points) >= 2:
            return self.control_points
        return (0.0, 1.0)

    def _data_points(self) -> tuple[float, ...]:
        if len(self.data_points) >= 2:
            return self.data_points
        return (float(self.data_min), float(self.data_max))


def normalized_tick_count(value) -> int:
    try:
        parsed = int(value)
    except Exception:
        parsed = DEFAULT_CONTRAST_TICKS
    return max(MIN_CONTRAST_TICKS, min(MAX_CONTRAST_TICKS, parsed))


def normalized_data_limits(limits) -> tuple[float, float] | None:
    try:
        if len(limits) < 2:
            return None
        raw_lo = limits[0]
        raw_hi = limits[1]
    except Exception:
        return None
    try:
        lo = float(raw_lo)
        hi = float(raw_hi)
    except Exception:
        return None
    if not isfinite(lo) or not isfinite(hi):
        return None
    if hi < lo:
        lo, hi = hi, lo
    if hi == lo:
        step = max(abs(lo), 1.0) * 1.0e-9
        lo -= step
        hi += step
    return (lo, hi)


def normalized_scale_points(
    control_points,
    data_points,
    domain: tuple[float, float] | None,
) -> tuple[tuple[float, ...], tuple[float, ...]] | None:
    if domain is None:
        return None
    try:
        raw_pairs = [
            (float(control_value), float(data_value))
            for control_value, data_value in zip(control_points, data_points, strict=False)
        ]
    except Exception:
        return None
    if len(raw_pairs) < 2:
        return None

    lo, hi = domain
    pairs = [(0.0, float(lo))]
    for control_value, data_value in raw_pairs:
        if not isfinite(control_value) or not isfinite(data_value):
            continue
        if not 0.0 < control_value < 1.0:
            continue
        if not float(lo) < data_value < float(hi):
            continue
        pairs.append((control_value, data_value))
    pairs.append((1.0, float(hi)))
    pairs.sort(key=lambda pair: (pair[0], pair[1]))

    normalized: list[tuple[float, float]] = []
    for control_value, data_value in pairs:
        if not normalized:
            normalized.append((control_value, data_value))
            continue
        prev_control, prev_data = normalized[-1]
        if data_value <= prev_data:
            continue
        if control_value <= prev_control:
            continue
        normalized.append((control_value, data_value))

    if len(normalized) < 2:
        return None
    if len(normalized) < 2:
        return None
    return (
        tuple(pair[0] for pair in normalized),
        tuple(pair[1] for pair in normalized),
    )


def interpolate_monotonic(
    value: float,
    x_points: tuple[float, ...],
    y_points: tuple[float, ...],
) -> float:
    if len(x_points) < 2 or len(y_points) < 2:
        return float(value)
    x = float(value)
    if x <= float(x_points[0]):
        return float(y_points[0])
    if x >= float(x_points[-1]):
        return float(y_points[-1])

    index = bisect_right(x_points, x)
    left = max(0, min(len(x_points) - 2, index - 1))
    right = left + 1
    x0 = float(x_points[left])
    x1 = float(x_points[right])
    y0 = float(y_points[left])
    y1 = float(y_points[right])
    if x1 <= x0:
        return y0
    t = (x - x0) / (x1 - x0)
    return y0 + t * (y1 - y0)


def format_contrast_value(value) -> str:
    try:
        parsed = float(value)
    except Exception:
        return ""
    if not isfinite(parsed):
        return ""
    absolute = abs(parsed)
    if absolute >= 10_000.0 or (0.0 < absolute < 0.001):
        return f"{parsed:.6g}"
    text = f"{parsed:.6f}".rstrip("0").rstrip(".")
    return text if text else "0"


__all__ = [
    "DEFAULT_CONTRAST_TICKS",
    "MAX_CONTRAST_TICKS",
    "MIN_CONTRAST_TICKS",
    "contrast_control_scale_t",
    "format_contrast_value",
    "interpolate_monotonic",
    "normalized_data_limits",
    "normalized_scale_points",
    "normalized_tick_count",
]
