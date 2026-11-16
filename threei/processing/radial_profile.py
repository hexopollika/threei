# Copyright (c) 2026 Sattarov T.N.
# Licensed under the MIT License
from __future__ import annotations

from dataclasses import dataclass
from threading import Lock
from typing import Any, Literal

import numpy as np
from scipy.interpolate import PchipInterpolator
from scipy.ndimage import gaussian_filter1d

from threei.processing.dtypes import as_scientific_float_array
from threei.processing.radial_profile_backends import (
    radial_profile_backend_resolution_t,
    resolve_radial_profile_backend,
)
from threei.processing.radial_profile_numba import (
    radial_mean_model_numba,
    radial_median_model_numba,
)


radial_profile_radius_mode_t = Literal["none", "profile", "result", "profile_and_result"]
radial_profile_output_mode_t = Literal[
    "radial_residual",
    "radial_profile_division",
    "relative_radial_residual",
]

DEFAULT_RADIAL_PROFILE_DIVISION_EPS = 1.0e-6


@dataclass(frozen=True, slots=True)
class radial_profile_request_t:
    image: np.ndarray
    center_yx: tuple[float, float]
    bin_width_px: float
    profile_smoothing_sigma_px: float = 0.0
    output_window_yx: tuple[int, int, int, int] | None = None
    backend: object = "reference_median"
    profile_masks: tuple["radial_profile_ellipse_mask_t", ...] = ()
    radius_mode: object = "none"
    processing_radius_px: float | None = None
    output_mode: object = "radial_residual"
    division_eps: float = DEFAULT_RADIAL_PROFILE_DIVISION_EPS
    algorithm_version: int = 2


@dataclass(frozen=True, slots=True)
class radial_profile_ellipse_mask_t:
    enabled: bool
    center_yx: tuple[float, float]
    radius_yx: tuple[float, float]
    angle_deg: float = 0.0


@dataclass(frozen=True, slots=True)
class radial_profile_result_t:
    image: np.ndarray
    radial_model: np.ndarray
    radial_profile: np.ndarray
    bin_width_px: float
    profile_smoothing_sigma_px: float
    profile_statistic: str
    backend_resolution: radial_profile_backend_resolution_t
    profile_masks: tuple[radial_profile_ellipse_mask_t, ...] = ()
    radius_mode: radial_profile_radius_mode_t = "none"
    processing_radius_px: float | None = None
    output_mode: radial_profile_output_mode_t = "radial_residual"
    division_eps: float = DEFAULT_RADIAL_PROFILE_DIVISION_EPS


@dataclass(frozen=True, slots=True)
class _resolved_radial_profile_request_t:
    source: np.ndarray
    source_identity: int
    center_yx: tuple[float, float]
    bin_width_px: float
    profile_smoothing_sigma_px: float
    output_window_yx: tuple[int, int, int, int] | None
    backend_resolution: radial_profile_backend_resolution_t
    profile_masks: tuple[radial_profile_ellipse_mask_t, ...]
    radius_mode: radial_profile_radius_mode_t
    processing_radius_px: float | None
    profile_radius_px: float | None
    result_radius_px: float | None
    output_mode: radial_profile_output_mode_t
    division_eps: float
    algorithm_version: int

    def cache_signature(self) -> tuple[Any, ...]:
        return (
            self.algorithm_version,
            int(self.source_identity),
            tuple(int(value) for value in self.source.shape),
            str(self.source.dtype),
            float(self.center_yx[0]),
            float(self.center_yx[1]),
            float(self.bin_width_px),
            float(self.profile_smoothing_sigma_px),
            str(self.backend_resolution.used),
            _profile_masks_signature(self.profile_masks),
            str(self.radius_mode),
            float(self.processing_radius_px) if self.processing_radius_px is not None else None,
        )


def compute_radial_profile(request: radial_profile_request_t) -> radial_profile_result_t:
    resolved = _resolve_radial_profile_request(request)
    model, profile, profile_statistic = _build_radial_model(
        resolved.source,
        resolved.center_yx,
        resolved.bin_width_px,
        resolved.profile_smoothing_sigma_px,
        resolved.backend_resolution,
        resolved.profile_masks,
        resolved.profile_radius_px,
        resolved.algorithm_version,
    )
    return _result_from_model(
        resolved,
        model,
        profile,
        profile_statistic,
    )


class radial_profile_runtime_t:
    def __init__(self) -> None:
        self._lock = Lock()
        self._signature: tuple[Any, ...] | None = None
        self._model: np.ndarray | None = None
        self._profile: np.ndarray | None = None

    def invalidate_all(self) -> None:
        with self._lock:
            self._signature = None
            self._model = None
            self._profile = None

    def compute(self, request: radial_profile_request_t) -> radial_profile_result_t:
        resolved = _resolve_radial_profile_request(request)
        signature = resolved.cache_signature()

        with self._lock:
            if self._signature != signature or self._model is None or self._profile is None:
                model, profile, _profile_statistic = _build_radial_model(
                    resolved.source,
                    resolved.center_yx,
                    resolved.bin_width_px,
                    resolved.profile_smoothing_sigma_px,
                    resolved.backend_resolution,
                    resolved.profile_masks,
                    resolved.profile_radius_px,
                    resolved.algorithm_version,
                )
                self._signature = signature
                self._model = np.asarray(model, dtype=resolved.source.dtype)
                self._profile = np.asarray(profile, dtype=resolved.source.dtype)

            model = self._model
            profile = self._profile
            if model is None or profile is None:
                raise RuntimeError("radial profile model cache is not initialized")

            return _result_from_model(
                resolved,
                model,
                profile,
                _profile_statistic_for_backend(resolved.backend_resolution),
            )


def _resolve_radial_profile_request(
    request: radial_profile_request_t,
) -> _resolved_radial_profile_request_t:
    source = _source_array(request.image)
    if request.algorithm_version not in (1, 2):
        raise ValueError("Unsupported radial profile algorithm version")
    bin_width_px = _positive_float(request.bin_width_px, fallback=1.0)
    smoothing_sigma_px = max(0.0, float(request.profile_smoothing_sigma_px))
    backend_resolution = resolve_radial_profile_backend(request.backend)
    profile_masks = normalized_radial_profile_ellipse_masks(request.profile_masks)
    radius_mode = normalized_radial_profile_radius_mode(request.radius_mode)
    output_mode = normalized_radial_profile_output_mode(request.output_mode)
    division_eps = normalized_radial_profile_division_eps(request.division_eps)
    processing_radius_px = normalized_radial_profile_processing_radius(
        request.processing_radius_px
    )
    if radius_mode == "none" or processing_radius_px is None:
        radius_mode = "none"
        processing_radius_px = None
    profile_radius_px = (
        processing_radius_px
        if radius_mode in {"profile", "profile_and_result"}
        else None
    )
    result_radius_px = (
        processing_radius_px
        if radius_mode in {"result", "profile_and_result"}
        else None
    )
    return _resolved_radial_profile_request_t(
        source=source,
        source_identity=int(id(request.image)),
        center_yx=_normalized_center_yx(request.center_yx),
        bin_width_px=bin_width_px,
        profile_smoothing_sigma_px=smoothing_sigma_px,
        output_window_yx=normalize_output_window_yx(request.output_window_yx, source.shape),
        backend_resolution=backend_resolution,
        profile_masks=profile_masks,
        radius_mode=radius_mode,
        processing_radius_px=processing_radius_px,
        profile_radius_px=profile_radius_px,
        result_radius_px=result_radius_px,
        output_mode=output_mode,
        division_eps=division_eps,
        algorithm_version=request.algorithm_version,
    )


def _result_from_model(
    resolved: _resolved_radial_profile_request_t,
    model: np.ndarray,
    profile: np.ndarray,
    profile_statistic: str,
) -> radial_profile_result_t:
    window = resolved.output_window_yx
    if window is None:
        source_view = resolved.source
        model_view = model
    else:
        y0, y1, x0, x1 = window
        source_view = resolved.source[y0:y1, x0:x1]
        model_view = model[y0:y1, x0:x1]

    image = _output_image(
        source_view,
        model_view,
        resolved.source.shape,
        resolved.center_yx,
        resolved.result_radius_px,
        window,
        resolved.output_mode,
        resolved.division_eps,
    )
    return radial_profile_result_t(
        image=image,
        radial_model=np.asarray(model_view, dtype=resolved.source.dtype),
        radial_profile=np.asarray(profile, dtype=resolved.source.dtype),
        bin_width_px=resolved.bin_width_px,
        profile_smoothing_sigma_px=resolved.profile_smoothing_sigma_px,
        profile_statistic=profile_statistic,
        backend_resolution=resolved.backend_resolution,
        profile_masks=resolved.profile_masks,
        radius_mode=resolved.radius_mode,
        processing_radius_px=resolved.processing_radius_px,
        output_mode=resolved.output_mode,
        division_eps=resolved.division_eps,
    )


def normalize_output_window_yx(
    output_window_yx: tuple[int, int, int, int] | None,
    image_shape: tuple[int, int] | tuple[int, ...],
) -> tuple[int, int, int, int] | None:
    if output_window_yx is None:
        return None
    if len(image_shape) != 2:
        return None
    image_h = int(image_shape[0])
    image_w = int(image_shape[1])
    try:
        y0, y1, x0, x1 = [int(value) for value in output_window_yx]
    except Exception:
        return None
    y0 = min(max(0, y0), image_h)
    y1 = min(max(y0, y1), image_h)
    x0 = min(max(0, x0), image_w)
    x1 = min(max(x0, x1), image_w)
    if y0 >= y1 or x0 >= x1:
        return None
    return (y0, y1, x0, x1)


def normalized_radial_profile_ellipse_mask(
    mask: radial_profile_ellipse_mask_t | None,
) -> radial_profile_ellipse_mask_t | None:
    if not isinstance(mask, radial_profile_ellipse_mask_t):
        return None
    if not bool(mask.enabled):
        return None
    try:
        center_y = float(mask.center_yx[0])
        center_x = float(mask.center_yx[1])
        radius_y = float(mask.radius_yx[0])
        radius_x = float(mask.radius_yx[1])
        angle_deg = float(mask.angle_deg)
    except Exception:
        return None
    values = (center_y, center_x, radius_y, radius_x, angle_deg)
    if not all(np.isfinite(value) for value in values):
        return None
    if radius_y <= 0.0 or radius_x <= 0.0:
        return None
    return radial_profile_ellipse_mask_t(
        enabled=True,
        center_yx=(center_y, center_x),
        radius_yx=(radius_y, radius_x),
        angle_deg=float((angle_deg + 90.0) % 180.0 - 90.0),
    )


def normalized_radial_profile_ellipse_masks(
    masks: tuple[radial_profile_ellipse_mask_t, ...]
    | list[radial_profile_ellipse_mask_t]
    | None,
) -> tuple[radial_profile_ellipse_mask_t, ...]:
    normalized: list[radial_profile_ellipse_mask_t] = []
    if masks is None:
        return tuple(normalized)
    try:
        raw_masks = tuple(masks)
    except Exception:
        raw_masks = ()
    for raw_mask in raw_masks:
        mask = normalized_radial_profile_ellipse_mask(raw_mask)
        if mask is not None:
            normalized.append(mask)
    return tuple(normalized)


def normalized_radial_profile_radius_mode(value: object) -> radial_profile_radius_mode_t:
    text = str(value or "none").strip().lower().replace("-", "_").replace(" ", "_")
    if text in {"off", "disabled", "false", "0"}:
        return "none"
    if text in {"profile_only", "profile"}:
        return "profile"
    if text in {"result_only", "result", "output", "output_only"}:
        return "result"
    if text in {"both", "profile_result", "profile_and_result", "profile+result"}:
        return "profile_and_result"
    return "none"


def normalized_radial_profile_processing_radius(value: float | None) -> float | None:
    if value is None:
        return None
    try:
        radius = float(value)
    except Exception:
        return None
    if not np.isfinite(radius) or radius <= 0.0:
        return None
    return radius


def normalized_radial_profile_output_mode(value: object) -> radial_profile_output_mode_t:
    text = (
        str(value or "radial_residual")
        .strip()
        .lower()
        .replace("-", "_")
        .replace(" ", "_")
    )
    if text in {"residual", "radial_residual", "source_minus_model"}:
        return "radial_residual"
    if text in {
        "division",
        "divide",
        "profile_division",
        "radial_division",
        "radial_profile_division",
        "division_by_radial_profile",
        "azimuthal_average_division",
        "azimuthal_median_division",
        "source_over_model",
    }:
        return "radial_profile_division"
    if text in {
        "fractional_radial_residual",
        "fractional_residual",
        "relative",
        "relative_residual",
        "relative_radial_residual",
        "source_over_model_minus_one",
    }:
        return "relative_radial_residual"
    return "radial_residual"


def normalized_radial_profile_division_eps(value: object) -> float:
    try:
        eps = float(value)
    except Exception:
        return DEFAULT_RADIAL_PROFILE_DIVISION_EPS
    if not np.isfinite(eps) or eps < 0.0:
        return DEFAULT_RADIAL_PROFILE_DIVISION_EPS
    return eps


def _source_array(image: np.ndarray) -> np.ndarray:
    source = as_scientific_float_array(image, copy=False)
    if source.ndim != 2:
        raise ValueError("radial profile requires a 2D image")
    return source


def _positive_float(value: float, *, fallback: float) -> float:
    resolved = float(value)
    if not np.isfinite(resolved) or resolved <= 0.0:
        return float(fallback)
    return resolved


def _normalized_center_yx(value: tuple[float, float]) -> tuple[float, float]:
    return (float(value[0]), float(value[1]))


def _radial_bin_index(
    shape: tuple[int, int],
    center_yx: tuple[float, float],
    bin_width_px: float,
) -> np.ndarray:
    yy, xx = np.indices(shape, dtype=np.float64)
    radius = np.sqrt((yy - float(center_yx[0])) ** 2 + (xx - float(center_yx[1])) ** 2)
    return np.floor(radius / float(bin_width_px)).astype(np.int64)


def _radial_bin_count(
    shape: tuple[int, int],
    center_yx: tuple[float, float],
    bin_width_px: float,
) -> int:
    image_h = int(shape[0])
    image_w = int(shape[1])
    corners_y = np.asarray((0.0, float(image_h - 1)), dtype=np.float64)
    corners_x = np.asarray((0.0, float(image_w - 1)), dtype=np.float64)
    max_radius = 0.0
    for corner_y in corners_y:
        for corner_x in corners_x:
            radius = float(
                np.hypot(corner_y - float(center_yx[0]), corner_x - float(center_yx[1]))
            )
            max_radius = max(max_radius, radius)
    return max(1, int(np.floor(max_radius / float(bin_width_px))) + 1)


def _build_radial_model(
    source: np.ndarray,
    center_yx: tuple[float, float],
    bin_width_px: float,
    smoothing_sigma_px: float,
    backend_resolution: radial_profile_backend_resolution_t,
    profile_masks: tuple[radial_profile_ellipse_mask_t, ...],
    profile_radius_px: float | None,
    algorithm_version: int,
) -> tuple[np.ndarray, np.ndarray, str]:
    exclude_mask = _ellipse_masks_array(source.shape, profile_masks)
    samples = np.isfinite(source)
    if exclude_mask is not None:
        samples &= ~exclude_mask
    radius_domain = _radius_domain_mask(source.shape, center_yx, profile_radius_px)
    if radius_domain is not None:
        samples &= radius_domain
    if not np.any(samples):
        raise ValueError("Radial profile cannot be estimated: no finite unmasked samples")
    if backend_resolution.used == "numba_median_exact":
        model, profile = radial_median_model_numba(
            source,
            center_yx,
            bin_width_px,
            _radial_bin_count(source.shape, center_yx, bin_width_px),
            exclude_mask=exclude_mask,
            profile_radius_px=profile_radius_px,
        )
        profile_statistic = "median"
    elif backend_resolution.used == "numba_mean_fast":
        model, profile = radial_mean_model_numba(
            source,
            center_yx,
            bin_width_px,
            _radial_bin_count(source.shape, center_yx, bin_width_px),
            exclude_mask=exclude_mask,
            profile_radius_px=profile_radius_px,
        )
        profile_statistic = "mean"
    else:
        bin_index = _radial_bin_index(source.shape, center_yx, bin_width_px)
        profile = _radial_median_profile(
            source,
            bin_index,
            exclude_mask,
            include_mask=_radius_domain_mask(source.shape, center_yx, profile_radius_px),
        )
        model = np.take(profile, bin_index).astype(source.dtype, copy=False)
        profile_statistic = "median"

    if smoothing_sigma_px > 0.0 and profile.size > 1:
        sigma_bins = float(smoothing_sigma_px) / float(bin_width_px)
        smoothed_profile = gaussian_filter1d(
            profile,
            sigma=sigma_bins,
            mode="nearest",
        ).astype(source.dtype, copy=False)
        if backend_resolution.used in {"numba_median_exact", "numba_mean_fast"}:
            bin_index = _radial_bin_index(source.shape, center_yx, bin_width_px)
        model = np.take(smoothed_profile, bin_index).astype(source.dtype, copy=False)
        profile = smoothed_profile

    if algorithm_version == 2:
        model = _continuous_radial_model(
            source, center_yx, bin_width_px, profile, profile_statistic,
            exclude_mask, profile_radius_px,
        )
    return model, profile, profile_statistic


def _continuous_radial_model(
    source: np.ndarray,
    center_yx: tuple[float, float],
    bin_width_px: float,
    profile: np.ndarray,
    profile_statistic: str,
    exclude_mask: np.ndarray | None,
    profile_radius_px: float | None,
) -> np.ndarray:
    # Knot geometry uses exactly the finite, unmasked samples of each statistic.
    yy, xx = np.ogrid[:source.shape[0], :source.shape[1]]
    radius_sq = (yy - center_yx[0]) ** 2 + (xx - center_yx[1]) ** 2
    bins = np.floor(np.sqrt(radius_sq) / bin_width_px).astype(np.int64)
    valid = np.isfinite(source)
    if exclude_mask is not None:
        valid &= ~exclude_mask
    if profile_radius_px is not None:
        valid &= radius_sq <= profile_radius_px ** 2
    sample_bins = bins[valid]
    sample_radii = radius_sq[valid]
    counts = np.bincount(sample_bins, minlength=profile.size)
    keys = np.flatnonzero(counts)
    if keys.size == 0:
        return np.zeros(source.shape, dtype=source.dtype)
    if profile_statistic == "mean":
        sums = np.bincount(sample_bins, weights=sample_radii, minlength=profile.size)
        knots = sums[keys] / counts[keys]
    else:
        # Sorting r² sorts the rings too; their median positions need no Python
        # loop over pixels and no second sorting of intensities.
        ordered = np.sort(sample_radii)
        ends = np.cumsum(counts[keys])
        starts = ends - counts[keys]
        knots = (ordered[(starts + ends - 1) // 2] + ordered[(starts + ends) // 2]) / 2
    values = np.asarray(profile[keys], dtype=np.float64)
    if keys.size == 1:
        return np.full(source.shape, values[0], dtype=source.dtype)
    model = PchipInterpolator(knots, values, extrapolate=False)(
        np.clip(radius_sq, knots[0], knots[-1])
    )
    # No inferred core from an excluded first ring. Outer continuation is
    # constant, including beyond a profile-only radius limit.
    if keys[0] == 0:
        inner = radius_sq < knots[0]
        slope = (values[1] - values[0]) / (knots[1] - knots[0])
        model[inner] = values[0] + slope * (radius_sq[inner] - knots[0])
    return np.asarray(model, dtype=source.dtype)


def _output_image(
    source_view: np.ndarray,
    model_view: np.ndarray,
    source_shape: tuple[int, int],
    center_yx: tuple[float, float],
    result_radius_px: float | None,
    window: tuple[int, int, int, int] | None,
    output_mode: radial_profile_output_mode_t,
    division_eps: float,
) -> np.ndarray:
    finite = np.isfinite(source_view) & np.isfinite(model_view)
    domain_mask = _radius_domain_mask(source_shape, center_yx, result_radius_px, window)

    if output_mode in {"radial_profile_division", "relative_radial_residual"}:
        division_domain = finite & (np.abs(model_view) > float(division_eps))
        image = np.full(source_view.shape, np.nan, dtype=source_view.dtype)
        np.divide(source_view, model_view, out=image, where=division_domain)
        if output_mode == "relative_radial_residual":
            image[division_domain] -= 1.0
    else:
        image = (source_view - model_view).astype(source_view.dtype, copy=False)
        if domain_mask is None and np.all(finite):
            return image
        image = np.array(image, dtype=source_view.dtype, copy=True)
        if not np.all(finite):
            image[~finite] = np.nan

    if domain_mask is not None:
        image[~domain_mask] = np.nan
    return image


def _radius_domain_mask(
    shape: tuple[int, int],
    center_yx: tuple[float, float],
    radius_px: float | None,
    window: tuple[int, int, int, int] | None = None,
) -> np.ndarray | None:
    radius = normalized_radial_profile_processing_radius(radius_px)
    if radius is None:
        return None
    if window is None:
        y0 = 0
        y1 = int(shape[0])
        x0 = 0
        x1 = int(shape[1])
    else:
        y0, y1, x0, x1 = window
    yy, xx = np.indices((int(y1) - int(y0), int(x1) - int(x0)), dtype=np.float64)
    yy += float(y0)
    xx += float(x0)
    radius_sq = (yy - float(center_yx[0])) ** 2 + (xx - float(center_yx[1])) ** 2
    return np.asarray(radius_sq <= float(radius) * float(radius), dtype=np.bool_)


def _ellipse_mask_array(
    shape: tuple[int, int],
    mask: radial_profile_ellipse_mask_t | None,
) -> np.ndarray | None:
    mask = normalized_radial_profile_ellipse_mask(mask)
    if mask is None:
        return None
    yy, xx = np.indices(shape, dtype=np.float64)
    center_y = float(mask.center_yx[0])
    center_x = float(mask.center_yx[1])
    radius_y = max(float(mask.radius_yx[0]), np.finfo(np.float64).eps)
    radius_x = max(float(mask.radius_yx[1]), np.finfo(np.float64).eps)
    angle = np.deg2rad(float(mask.angle_deg))
    cos_angle = float(np.cos(angle))
    sin_angle = float(np.sin(angle))
    delta_y = yy - center_y
    delta_x = xx - center_x
    local_x = cos_angle * delta_x + sin_angle * delta_y
    local_y = -sin_angle * delta_x + cos_angle * delta_y
    ellipse = (local_y / radius_y) ** 2 + (local_x / radius_x) ** 2
    return np.asarray(ellipse <= 1.0, dtype=np.bool_)


def _ellipse_masks_array(
    shape: tuple[int, int],
    profile_masks: tuple[radial_profile_ellipse_mask_t, ...],
) -> np.ndarray | None:
    masks = normalized_radial_profile_ellipse_masks(profile_masks)
    if not masks:
        return None
    combined = np.zeros(shape, dtype=np.bool_)
    for mask in masks:
        mask_array = _ellipse_mask_array(shape, mask)
        if mask_array is not None:
            combined |= mask_array
    return combined


def _ellipse_mask_signature(
    mask: radial_profile_ellipse_mask_t | None,
) -> tuple[object, ...]:
    mask = normalized_radial_profile_ellipse_mask(mask)
    if mask is None:
        return ("none",)
    return (
        "ellipse",
        float(mask.center_yx[0]),
        float(mask.center_yx[1]),
        float(mask.radius_yx[0]),
        float(mask.radius_yx[1]),
        float(mask.angle_deg),
    )


def _profile_masks_signature(
    profile_masks: tuple[radial_profile_ellipse_mask_t, ...],
) -> tuple[object, ...]:
    masks = normalized_radial_profile_ellipse_masks(profile_masks)
    if not masks:
        return ("none",)
    return tuple(_ellipse_mask_signature(mask) for mask in masks)


def _profile_statistic_for_backend(
    backend_resolution: radial_profile_backend_resolution_t,
) -> str:
    if backend_resolution.used == "numba_mean_fast":
        return "mean"
    return "median"


def _radial_median_profile(
    source: np.ndarray,
    bin_index: np.ndarray,
    exclude_mask: np.ndarray | None = None,
    include_mask: np.ndarray | None = None,
) -> np.ndarray:
    flat_bins = np.asarray(bin_index, dtype=np.int64).reshape(-1)
    flat_values = np.asarray(source).reshape(-1)
    bin_count = int(np.max(flat_bins)) + 1 if flat_bins.size > 0 else 1
    profile = np.full(bin_count, np.nan, dtype=source.dtype)

    finite = np.isfinite(flat_values)
    if include_mask is not None:
        flat_include = np.asarray(include_mask, dtype=np.bool_).reshape(-1)
        if flat_include.shape == flat_values.shape:
            finite = finite & flat_include
    if exclude_mask is not None:
        flat_exclude = np.asarray(exclude_mask, dtype=np.bool_).reshape(-1)
        if flat_exclude.shape == flat_values.shape:
            finite = finite & ~flat_exclude
    if not np.any(finite):
        return np.zeros(bin_count, dtype=source.dtype)

    finite_bins = flat_bins[finite]
    finite_values = flat_values[finite]
    order = np.argsort(finite_bins, kind="stable")
    sorted_bins = finite_bins[order]
    sorted_values = finite_values[order]
    starts = np.concatenate((
        np.asarray([0], dtype=np.int64),
        np.flatnonzero(np.diff(sorted_bins)) + 1,
    ))
    ends = np.concatenate((starts[1:], np.asarray([sorted_bins.size], dtype=np.int64)))
    for start, end in zip(starts, ends, strict=True):
        bin_id = int(sorted_bins[int(start)])
        profile[bin_id] = np.median(sorted_values[int(start):int(end)])

    return _fill_missing_profile_bins(profile)


def _fill_missing_profile_bins(profile: np.ndarray) -> np.ndarray:
    finite = np.isfinite(profile)
    if np.all(finite):
        return profile.astype(profile.dtype, copy=False)
    if not np.any(finite):
        return np.zeros(profile.shape, dtype=profile.dtype)
    indices = np.arange(profile.size, dtype=np.float64)
    filled = np.interp(indices, indices[finite], profile[finite])
    return filled.astype(profile.dtype, copy=False)


__all__ = [
    "compute_radial_profile",
    "DEFAULT_RADIAL_PROFILE_DIVISION_EPS",
    "normalize_output_window_yx",
    "normalized_radial_profile_ellipse_mask",
    "normalized_radial_profile_ellipse_masks",
    "normalized_radial_profile_output_mode",
    "normalized_radial_profile_processing_radius",
    "normalized_radial_profile_radius_mode",
    "normalized_radial_profile_division_eps",
    "radial_profile_ellipse_mask_t",
    "radial_profile_output_mode_t",
    "radial_profile_radius_mode_t",
    "radial_profile_request_t",
    "radial_profile_result_t",
    "radial_profile_runtime_t",
]
