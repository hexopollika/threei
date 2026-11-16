"""Compare scenes only when their fixed source samples and grids agree."""
from dataclasses import dataclass

import numpy as np

from threei.processing.sr_psf_diagnostics import frame_t


@dataclass(frozen=True, slots=True)
class source_t:
    path: str
    hdu: int
    stamp: tuple[int, int]
    center_yx: tuple[float, float]


@dataclass(frozen=True, slots=True)
class scene_t:
    image: np.ndarray
    scale: int
    target_yx: tuple[float, float]
    grid_header: str
    sources: tuple[source_t, ...]
    diagnostics: tuple[frame_t, ...]


def difference(first: scene_t, second: scene_t) -> np.ndarray:
    if (first.scale != second.scale or first.target_yx != second.target_yx
            or first.grid_header != second.grid_header or first.sources != second.sources
            or first.image.shape != second.image.shape or len(first.diagnostics) != len(second.diagnostics)
            or len(first.diagnostics) != len(first.sources) or not first.sources):
        raise ValueError('Comparison requires the same sources, fixed centres and output grid')
    if not np.all(np.isfinite(first.image)) or not np.all(np.isfinite(second.image)):
        raise ValueError('Comparison requires finite reconstructed scenes')
    for a, b in zip(first.diagnostics, second.diagnostics, strict=True):
        if (a.bounds_xy != b.bounds_xy or a.center_yx != b.center_yx
                or not np.array_equal(a.weight, b.weight) or not np.array_equal(a.science, b.science)):
            raise ValueError('Comparison requires identical observed samples, weights and masks')
    return second.image-first.image
