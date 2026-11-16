# Copyright (c) 2026 Sattarov T.N.
# Licensed under the MIT License
from __future__ import annotations

from dataclasses import dataclass
from typing import Literal, cast

import numpy as np
from scipy import ndimage as ndi

from threei.operation import checkpoint
from threei.analysis.mask_geometry import robust_sigma, component_geometry, component_geometry_t
from threei.ui.masks.model import image_mask_t, normalized_masks


image_mask_auto_mode_t = Literal["objects", "trails", "both"]
image_mask_auto_candidate_kind_t = Literal["object", "trail"]
DEFAULT_AUTO_SIGMA_THRESHOLD = 5.0


@dataclass(frozen=True, slots=True)
class image_mask_auto_params_t:
    sigma_threshold: float = DEFAULT_AUTO_SIGMA_THRESHOLD
    min_area_px: int = 3
    max_area_fraction: float = 0.02
    max_objects: int = 32
    padding_px: float = 4.0
    center_guard_px: float = 16.0
    min_trail_area_px: int = 6
    min_trail_length_px: float = 12.0
    min_trail_elongation: float = 4.0
    max_trail_width_px: float = 32.0
    max_trail_area_fraction: float = 0.1
    trail_closing_iterations: int = 1
    max_trails: int = 16


@dataclass(frozen=True, slots=True)
class image_mask_auto_candidate_t:
    center_yx: tuple[float, float]
    radius_yx: tuple[float, float]
    area_px: int
    peak_value: float
    angle_deg: float = 0.0
    kind: image_mask_auto_candidate_kind_t = "object"

    def to_payload(self) -> dict:
        return {
            "name": f"auto {self.kind}",
            "enabled": True,
            "origin": "auto",
            "shape": "ellipse",
            "center_yx": tuple(self.center_yx),
            "radius_yx": tuple(self.radius_yx),
            "angle_deg": float(self.angle_deg),
        }


def detect_bright_mask_candidates(
    image,
    *,
    target_center_yx: tuple[float, float] | None,
    existing_masks=(),
    params: image_mask_auto_params_t | None = None,
    mode: image_mask_auto_mode_t = "objects",
) -> tuple[image_mask_auto_candidate_t, ...]:
    checkpoint("Measuring image background…")
    params = params or image_mask_auto_params_t()
    data = np.asarray(image, dtype=np.float64)
    if data.ndim != 2:
        return ()
    center_yx = _normalized_center_yx(target_center_yx)
    if center_yx is None:
        return ()
    finite = np.isfinite(data)
    values = data[finite]
    if values.size <= 0:
        return ()
    median = float(np.median(values))
    sigma = robust_sigma(values, median)
    if not np.isfinite(sigma) or sigma <= 0.0:
        return ()
    threshold = median + max(0.0, float(params.sigma_threshold)) * sigma
    if not np.isfinite(threshold):
        return ()

    bright = finite & (data > threshold)
    bright &= ~_center_guard_mask(
        data.shape,
        center_yx,
        max(0.0, float(params.center_guard_px)),
    )
    if not np.any(bright):
        return ()

    resolved_mode = normalized_image_mask_auto_mode(mode)
    candidates: list[image_mask_auto_candidate_t] = []
    if resolved_mode in {"objects", "both"}:
        labels, label_count = cast(tuple[np.ndarray, int], ndi.label(bright))
        candidates.extend(
            _component_candidates(
                data,
                labels,
                int(label_count),
                median,
                params,
                exclude_trails=True,
            )
        )
    if resolved_mode in {"trails", "both"}:
        candidates.extend(
            _trail_candidates(
                data,
                bright,
                center_yx,
                median,
                params,
            )
        )
    existing = normalized_masks(existing_masks)
    filtered = [
        candidate
        for candidate in candidates
        if not _duplicates_existing_mask(candidate, existing)
    ]
    filtered.sort(key=lambda candidate: (-candidate.peak_value, -candidate.area_px))
    max_candidates = max(0, int(params.max_objects))
    if resolved_mode == "trails":
        max_candidates = max(0, int(params.max_trails))
    elif resolved_mode == "both":
        max_candidates += max(0, int(params.max_trails))
    return tuple(filtered[:max_candidates])


def normalized_image_mask_auto_mode(value) -> image_mask_auto_mode_t:
    text = str(value or "objects").strip().lower()
    if text == "trails":
        return "trails"
    if text == "both":
        return "both"
    return "objects"


def _normalized_center_yx(center_yx) -> tuple[float, float] | None:
    try:
        center_y = float(center_yx[0])
        center_x = float(center_yx[1])
    except Exception:
        return None
    if not np.isfinite(center_y) or not np.isfinite(center_x):
        return None
    return center_y, center_x


def _center_guard_mask(
    shape: tuple[int, int],
    center_yx: tuple[float, float],
    radius_px: float,
) -> np.ndarray:
    if radius_px <= 0.0:
        return np.zeros(shape, dtype=np.bool_)
    yy, xx = np.indices(shape, dtype=np.float64)
    radius_sq = (yy - center_yx[0]) ** 2 + (xx - center_yx[1]) ** 2
    return np.asarray(radius_sq <= float(radius_px) ** 2, dtype=np.bool_)


def _component_candidates(
    data: np.ndarray,
    labels: np.ndarray,
    label_count: int,
    median: float,
    params: image_mask_auto_params_t,
    *,
    exclude_trails: bool = False,
) -> tuple[image_mask_auto_candidate_t, ...]:
    objects = ndi.find_objects(labels)
    min_area = max(1, int(params.min_area_px))
    max_area = int(max(min_area, round(data.size * max(0.0, params.max_area_fraction))))
    padding = max(0.0, float(params.padding_px))
    candidates: list[image_mask_auto_candidate_t] = []
    for label_id in range(1, label_count + 1):
        checkpoint("Finding objects…", label_id - 1, label_count, "regions")
        if label_id > len(objects):
            break
        slices = objects[label_id - 1]
        if slices is None:
            continue
        component = labels[slices] == label_id
        area = int(np.count_nonzero(component))
        if area < min_area or area > max_area:
            continue
        local_y, local_x = np.nonzero(component)
        offset_y = int(slices[0].start or 0)
        offset_x = int(slices[1].start or 0)
        y = local_y.astype(np.float64) + float(offset_y)
        x = local_x.astype(np.float64) + float(offset_x)
        geometry = component_geometry(y, x)
        if bool(exclude_trails) and _is_trail_geometry(geometry, area, params):
            continue
        values = data[
            local_y.astype(np.int64) + offset_y,
            local_x.astype(np.int64) + offset_x,
        ]
        center_y, center_x = _weighted_component_center(y, x, values, median)
        radius_y = 0.5 * (float(np.max(y)) - float(np.min(y)) + 1.0) + padding
        radius_x = 0.5 * (float(np.max(x)) - float(np.min(x)) + 1.0) + padding
        candidates.append(
            image_mask_auto_candidate_t(
                center_yx=(center_y, center_x),
                radius_yx=(max(1.0, radius_y), max(1.0, radius_x)),
                area_px=area,
                peak_value=float(np.max(values)),
                angle_deg=0.0,
                kind="object",
            )
        )
    return tuple(candidates)


def _trail_candidates(
    data: np.ndarray,
    bright: np.ndarray,
    target_center_yx: tuple[float, float],
    median: float,
    params: image_mask_auto_params_t,
) -> tuple[image_mask_auto_candidate_t, ...]:
    iterations = max(0, int(params.trail_closing_iterations))
    trail_pixels = np.asarray(bright, dtype=np.bool_)
    if iterations > 0:
        trail_pixels = ndi.binary_closing(
            trail_pixels,
            structure=np.ones((3, 3), dtype=np.bool_),
            iterations=iterations,
        )
        trail_pixels &= ~_center_guard_mask(
            data.shape,
            target_center_yx,
            max(0.0, float(params.center_guard_px)),
        )
    labels, label_count = cast(tuple[np.ndarray, int], ndi.label(
        trail_pixels,
        structure=np.ones((3, 3), dtype=np.int8),
    ))
    if int(label_count) <= 0:
        return ()
    max_area = max(
        int(params.min_trail_area_px),
        int(round(data.size * max(0.0, float(params.max_trail_area_fraction)))),
    )
    padding = max(0.0, float(params.padding_px))
    candidates: list[image_mask_auto_candidate_t] = []
    objects = ndi.find_objects(labels)
    for label_id, slices in enumerate(objects, start=1):
        checkpoint("Finding trails…", label_id - 1, len(objects), "regions")
        if slices is None:
            continue
        component = labels[slices] == label_id
        local_y, local_x = np.nonzero(component)
        offset_y = int(slices[0].start or 0)
        offset_x = int(slices[1].start or 0)
        y = local_y.astype(np.int64) + offset_y
        x = local_x.astype(np.int64) + offset_x
        area = int(y.size)
        if area < max(2, int(params.min_trail_area_px)) or area > max_area:
            continue
        geometry = component_geometry(
            y.astype(np.float64),
            x.astype(np.float64),
        )
        if not _is_trail_geometry(geometry, area, params):
            continue
        values = data[y, x]
        candidates.append(
            image_mask_auto_candidate_t(
                center_yx=geometry.center_yx,
                radius_yx=(
                    max(1.0, float(geometry.radius_yx[0]) + padding),
                    max(1.0, float(geometry.radius_yx[1]) + padding),
                ),
                area_px=area,
                peak_value=float(np.max(values) if values.size else median),
                angle_deg=geometry.angle_deg,
                kind="trail",
            )
        )
    candidates.sort(key=lambda candidate: (-candidate.peak_value, -candidate.area_px))
    return tuple(candidates[: max(0, int(params.max_trails))])


def _is_trail_geometry(
    geometry: component_geometry_t,
    area: int,
    params: image_mask_auto_params_t,
) -> bool:
    if int(area) < max(2, int(params.min_trail_area_px)):
        return False
    if float(geometry.length_px) < max(1.0, float(params.min_trail_length_px)):
        return False
    if float(geometry.width_px) > max(1.0, float(params.max_trail_width_px)):
        return False
    elongation = float(geometry.length_px) / max(1.0, float(geometry.width_px))
    return elongation >= max(1.0, float(params.min_trail_elongation))


def _weighted_component_center(
    y: np.ndarray,
    x: np.ndarray,
    values: np.ndarray,
    median: float,
) -> tuple[float, float]:
    weights = np.maximum(0.0, np.asarray(values, dtype=np.float64) - float(median))
    weight_sum = float(np.sum(weights))
    if np.isfinite(weight_sum) and weight_sum > 0.0:
        return (
            float(np.sum(y * weights) / weight_sum),
            float(np.sum(x * weights) / weight_sum),
        )
    return float(np.mean(y)), float(np.mean(x))


def _duplicates_existing_mask(
    candidate: image_mask_auto_candidate_t,
    existing_masks: tuple[image_mask_t, ...],
) -> bool:
    center_y, center_x = candidate.center_yx
    radius_y, radius_x = candidate.radius_yx
    for mask in existing_masks:
        normalized = mask.normalized()
        if normalized is None:
            continue
        scale_y = max(1.0, float(radius_y), float(normalized.radius_yx[0]))
        scale_x = max(1.0, float(radius_x), float(normalized.radius_yx[1]))
        dy = (float(center_y) - float(normalized.center_yx[0])) / scale_y
        dx = (float(center_x) - float(normalized.center_yx[1])) / scale_x
        if dy * dy + dx * dx <= 1.0:
            return True
    return False


__all__ = [
    "DEFAULT_AUTO_SIGMA_THRESHOLD",
    "detect_bright_mask_candidates",
    "image_mask_auto_candidate_t",
    "image_mask_auto_params_t",
    "image_mask_auto_mode_t",
    "normalized_image_mask_auto_mode",
]
