"""Full-source background hypotheses and signed candidate extraction for MAGS."""
from __future__ import annotations

import numpy as np
from scipy.ndimage import label
from scipy.special import ndtri


def noise_sigma(image: np.ndarray) -> float:
    values = np.concatenate((np.diff(image, axis=0).ravel(), np.diff(image, axis=1).ravel()))
    values = values[np.isfinite(values)]
    if not values.size:
        return 0.0
    return float(np.median(np.abs(values - np.median(values))) / (0.67448975 * np.sqrt(2)))


def background_models(image: np.ndarray, center: tuple[float, float], noise: float):
    yy, xx = np.indices(image.shape, dtype=np.float64)
    radii = np.hypot(yy - center[0], xx - center[1])
    for width in (1.0, 2.0):
        bins = np.rint(radii / width).astype(np.int64).ravel()
        order = np.argsort(bins, kind="stable")
        keys, starts = np.unique(bins[order], return_index=True)
        groups = np.split(image.ravel()[order], starts[1:])
        profiles = np.array([np.quantile(group[np.isfinite(group)], (0.25, 0.5, 0.75))
                             if np.isfinite(group).any() else [np.nan] * 3 for group in groups]).T
        for q, profile in zip((0.25, 0.5, 0.75), profiles):
            valid = np.isfinite(profile)
            if not valid.any():
                background = np.zeros_like(image)
            else:
                background = np.interp(radii, keys[valid] * width,
                                       profile[valid] - float(ndtri(q)) * noise).astype(image.dtype)
            yield (width, q), background


def candidates(image: np.ndarray, background: np.ndarray, threshold: float) -> np.ndarray:
    residual = image - background
    output = np.zeros_like(image)
    for sign in (-1, 1):
        components, count = label(sign * residual > threshold * 0.5, np.ones((3, 3)))
        if not count:
            continue
        sizes = np.bincount(components.ravel())
        seeds = np.unique(components[sign * residual > threshold * (4.0 / 3.0)])
        keep = np.zeros(count + 1, dtype=bool)
        keep[seeds] = sizes[seeds] >= 3
        keep[0] = False
        mask = keep[components]
        output[mask] = residual[mask]
    return output
