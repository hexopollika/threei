# Copyright (c) 2026 Sattarov T.N.
# Licensed under the MIT License
from __future__ import annotations

import numpy as np

try:
    from numba import njit as _njit
except Exception:
    _njit = None


def numba_available() -> bool:
    return _njit is not None


def numba_unavailable_reason() -> str:
    if numba_available():
        return ""
    return "numba unavailable"


if _njit is not None:

    @_njit(cache=True, nogil=True)
    def _radial_mean_model_kernel(
        source: np.ndarray,
        exclude_mask: np.ndarray,
        model: np.ndarray,
        profile: np.ndarray,
        center_y: float,
        center_x: float,
        bin_width_px: float,
        has_profile_radius: bool,
        profile_radius_px: float,
    ) -> None:
        sums = np.zeros(profile.shape[0], dtype=np.float64)
        counts = np.zeros(profile.shape[0], dtype=np.int64)
        height = source.shape[0]
        width = source.shape[1]
        profile_radius_sq = profile_radius_px * profile_radius_px

        for y in range(height):
            dy = float(y) - center_y
            for x in range(width):
                if exclude_mask[y, x]:
                    continue
                dx = float(x) - center_x
                radius_sq = dy * dy + dx * dx
                if has_profile_radius and radius_sq > profile_radius_sq:
                    continue
                value = float(source[y, x])
                if not np.isfinite(value):
                    continue
                bin_id = int(np.floor(np.sqrt(radius_sq) / bin_width_px))
                if bin_id < 0:
                    bin_id = 0
                if bin_id >= sums.shape[0]:
                    bin_id = sums.shape[0] - 1
                sums[bin_id] += value
                counts[bin_id] += 1

        last_value = 0.0
        for bin_id in range(profile.shape[0]):
            if counts[bin_id] > 0:
                last_value = sums[bin_id] / float(counts[bin_id])
            profile[bin_id] = last_value

        next_value = 0.0
        for bin_id in range(profile.shape[0] - 1, -1, -1):
            if counts[bin_id] > 0:
                next_value = profile[bin_id]
            elif profile[bin_id] == 0.0:
                profile[bin_id] = next_value

        for y in range(height):
            dy = float(y) - center_y
            for x in range(width):
                dx = float(x) - center_x
                bin_id = int(np.floor(np.sqrt(dy * dy + dx * dx) / bin_width_px))
                if bin_id < 0:
                    bin_id = 0
                if bin_id >= profile.shape[0]:
                    bin_id = profile.shape[0] - 1
                model[y, x] = profile[bin_id]

    @_njit(cache=True, nogil=True)
    def _fill_missing_profile_bins_kernel(
        profile: np.ndarray,
        counts: np.ndarray,
    ) -> None:
        first_valid = -1
        last_valid = -1
        for bin_id in range(profile.shape[0]):
            if counts[bin_id] > 0:
                if first_valid < 0:
                    first_valid = bin_id
                last_valid = bin_id

        if first_valid < 0:
            for bin_id in range(profile.shape[0]):
                profile[bin_id] = 0.0
            return

        for bin_id in range(0, first_valid):
            profile[bin_id] = profile[first_valid]
        for bin_id in range(last_valid + 1, profile.shape[0]):
            profile[bin_id] = profile[last_valid]

        left = first_valid
        while left < last_valid:
            right = left + 1
            while right <= last_valid and counts[right] <= 0:
                right += 1
            if right > last_valid:
                break
            if right > left + 1:
                left_value = float(profile[left])
                right_value = float(profile[right])
                span = float(right - left)
                for bin_id in range(left + 1, right):
                    fraction = float(bin_id - left) / span
                    profile[bin_id] = left_value + (right_value - left_value) * fraction
            left = right

    @_njit(cache=True, nogil=True)
    def _radial_median_model_kernel(
        source: np.ndarray,
        exclude_mask: np.ndarray,
        model: np.ndarray,
        profile: np.ndarray,
        center_y: float,
        center_x: float,
        bin_width_px: float,
        has_profile_radius: bool,
        profile_radius_px: float,
    ) -> None:
        counts = np.zeros(profile.shape[0], dtype=np.int64)
        height = source.shape[0]
        width = source.shape[1]
        profile_radius_sq = profile_radius_px * profile_radius_px

        for y in range(height):
            dy = float(y) - center_y
            for x in range(width):
                if exclude_mask[y, x]:
                    continue
                dx = float(x) - center_x
                radius_sq = dy * dy + dx * dx
                if has_profile_radius and radius_sq > profile_radius_sq:
                    continue
                value = float(source[y, x])
                if not np.isfinite(value):
                    continue
                bin_id = int(np.floor(np.sqrt(radius_sq) / bin_width_px))
                if bin_id < 0:
                    bin_id = 0
                if bin_id >= counts.shape[0]:
                    bin_id = counts.shape[0] - 1
                counts[bin_id] += 1

        offsets = np.empty(profile.shape[0] + 1, dtype=np.int64)
        offsets[0] = 0
        for bin_id in range(profile.shape[0]):
            offsets[bin_id + 1] = offsets[bin_id] + counts[bin_id]

        values = np.empty(offsets[profile.shape[0]], dtype=np.float64)
        cursor = np.empty(profile.shape[0], dtype=np.int64)
        for bin_id in range(profile.shape[0]):
            cursor[bin_id] = offsets[bin_id]

        for y in range(height):
            dy = float(y) - center_y
            for x in range(width):
                if exclude_mask[y, x]:
                    continue
                dx = float(x) - center_x
                radius_sq = dy * dy + dx * dx
                if has_profile_radius and radius_sq > profile_radius_sq:
                    continue
                value = float(source[y, x])
                if not np.isfinite(value):
                    continue
                bin_id = int(np.floor(np.sqrt(radius_sq) / bin_width_px))
                if bin_id < 0:
                    bin_id = 0
                if bin_id >= counts.shape[0]:
                    bin_id = counts.shape[0] - 1
                write_index = cursor[bin_id]
                values[write_index] = value
                cursor[bin_id] = write_index + 1

        for bin_id in range(profile.shape[0]):
            start = offsets[bin_id]
            end = offsets[bin_id + 1]
            count = end - start
            if count <= 0:
                profile[bin_id] = np.nan
                continue
            sorted_values = np.sort(values[start:end])
            midpoint = count // 2
            if count % 2 == 1:
                profile[bin_id] = sorted_values[midpoint]
            else:
                profile[bin_id] = 0.5 * (sorted_values[midpoint - 1] + sorted_values[midpoint])

        _fill_missing_profile_bins_kernel(profile, counts)

        for y in range(height):
            dy = float(y) - center_y
            for x in range(width):
                dx = float(x) - center_x
                bin_id = int(np.floor(np.sqrt(dy * dy + dx * dx) / bin_width_px))
                if bin_id < 0:
                    bin_id = 0
                if bin_id >= profile.shape[0]:
                    bin_id = profile.shape[0] - 1
                model[y, x] = profile[bin_id]

else:
    _radial_mean_model_kernel = None
    _radial_median_model_kernel = None


def radial_mean_model_numba(
    source: np.ndarray,
    center_yx: tuple[float, float],
    bin_width_px: float,
    bin_count: int,
    *,
    exclude_mask: np.ndarray | None = None,
    profile_radius_px: float | None = None,
) -> tuple[np.ndarray, np.ndarray]:
    if _radial_mean_model_kernel is None:
        raise RuntimeError(numba_unavailable_reason())
    source_array = np.asarray(source)
    if exclude_mask is None:
        exclude_mask_array = np.zeros(source_array.shape, dtype=np.bool_)
    else:
        exclude_mask_array = np.asarray(exclude_mask, dtype=np.bool_)
        if exclude_mask_array.shape != source_array.shape:
            exclude_mask_array = np.zeros(source_array.shape, dtype=np.bool_)
    model = np.empty(source_array.shape, dtype=source_array.dtype)
    profile = np.empty(max(1, int(bin_count)), dtype=source_array.dtype)
    has_profile_radius = profile_radius_px is not None
    resolved_profile_radius = float(profile_radius_px) if profile_radius_px is not None else 0.0
    _radial_mean_model_kernel(
        source_array,
        exclude_mask_array,
        model,
        profile,
        float(center_yx[0]),
        float(center_yx[1]),
        float(bin_width_px),
        bool(has_profile_radius),
        float(resolved_profile_radius),
    )
    return model, profile


def radial_median_model_numba(
    source: np.ndarray,
    center_yx: tuple[float, float],
    bin_width_px: float,
    bin_count: int,
    *,
    exclude_mask: np.ndarray | None = None,
    profile_radius_px: float | None = None,
) -> tuple[np.ndarray, np.ndarray]:
    if _radial_median_model_kernel is None:
        raise RuntimeError(numba_unavailable_reason())
    source_array = np.asarray(source)
    if exclude_mask is None:
        exclude_mask_array = np.zeros(source_array.shape, dtype=np.bool_)
    else:
        exclude_mask_array = np.asarray(exclude_mask, dtype=np.bool_)
        if exclude_mask_array.shape != source_array.shape:
            exclude_mask_array = np.zeros(source_array.shape, dtype=np.bool_)
    model = np.empty(source_array.shape, dtype=source_array.dtype)
    profile = np.empty(max(1, int(bin_count)), dtype=source_array.dtype)
    has_profile_radius = profile_radius_px is not None
    resolved_profile_radius = float(profile_radius_px) if profile_radius_px is not None else 0.0
    _radial_median_model_kernel(
        source_array,
        exclude_mask_array,
        model,
        profile,
        float(center_yx[0]),
        float(center_yx[1]),
        float(bin_width_px),
        bool(has_profile_radius),
        float(resolved_profile_radius),
    )
    return model, profile


__all__ = [
    "numba_available",
    "numba_unavailable_reason",
    "radial_median_model_numba",
    "radial_mean_model_numba",
]
