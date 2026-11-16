"""Shared background statistics and component geometry for image masks."""
from dataclasses import dataclass

import numpy as np


def robust_sigma(values: np.ndarray, median: float) -> float:
    deviations = np.abs(values - float(median))
    mad = float(np.median(deviations))
    sigma = 1.4826 * mad
    if np.isfinite(sigma) and sigma > 0.0:
        return sigma
    try:
        sigma = float(np.std(values))
    except Exception:
        sigma = 0.0
    if np.isfinite(sigma) and sigma > 0.0:
        return sigma
    return 0.0


@dataclass(frozen=True, slots=True)
class component_geometry_t:
    center_yx: tuple[float, float]
    radius_yx: tuple[float, float]
    angle_deg: float
    length_px: float
    width_px: float


def component_geometry(
    y: np.ndarray,
    x: np.ndarray,
) -> component_geometry_t:
    points = np.column_stack((x, y)).astype(np.float64, copy=False)
    mean_xy = np.mean(points, axis=0)
    centered = points - mean_xy
    covariance = centered.T @ centered / max(1, int(points.shape[0]))
    eigenvalues, eigenvectors = np.linalg.eigh(covariance)
    major_xy = np.asarray(eigenvectors[:, int(np.argmax(eigenvalues))], dtype=np.float64)
    if major_xy[0] < 0.0:
        major_xy = -major_xy
    minor_xy = np.asarray((-major_xy[1], major_xy[0]), dtype=np.float64)
    major_projection = centered @ major_xy
    minor_projection = centered @ minor_xy
    major_min = float(np.min(major_projection))
    major_max = float(np.max(major_projection))
    minor_min = float(np.min(minor_projection))
    minor_max = float(np.max(minor_projection))
    center_xy = (
        mean_xy
        + 0.5 * (major_min + major_max) * major_xy
        + 0.5 * (minor_min + minor_max) * minor_xy
    )
    length = max(1.0, major_max - major_min + 1.0)
    width = max(1.0, minor_max - minor_min + 1.0)
    return component_geometry_t(
        center_yx=(float(center_xy[1]), float(center_xy[0])),
        radius_yx=(0.5 * width, 0.5 * length),
        angle_deg=float(np.rad2deg(np.arctan2(major_xy[1], major_xy[0]))),
        length_px=length,
        width_px=width,
    )
