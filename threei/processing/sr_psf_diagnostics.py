"""Forward evidence for a fixed-centre PSF reconstruction."""
from dataclasses import dataclass
from typing import TypedDict

import numpy as np

from threei.operation import checkpoint
from threei.processing.sr_psf_solver import observation_t


@dataclass(frozen=True, slots=True)
class frame_t:
    bounds_xy: tuple[int, int, int, int]
    center_yx: tuple[float, float]
    science: np.ndarray
    weight: np.ndarray
    prediction: np.ndarray
    residual: np.ndarray


class payload_t(TypedDict):
    version: int
    bounds_xy: list[int]
    center_yx: list[float]
    science: list[list[float]] | np.ndarray
    weight: list[list[float]] | np.ndarray
    prediction: list[list[float]] | np.ndarray
    residual: list[list[float]] | np.ndarray


def create(observation: observation_t, scene: np.ndarray,
           bounds_xy: tuple[int, int, int, int], center_yx: tuple[float, float]) -> frame_t:
    checkpoint('Evaluating per-frame forward residuals')
    prediction = observation.operator.forward(scene)
    residual = (observation.science-prediction)*np.sqrt(observation.weight)
    values = [observation.science.copy(), observation.weight.copy(), prediction, residual]
    for value in values:
        value.setflags(write=False)
    return frame_t(bounds_xy, center_yx, *values)


def encode(frame: frame_t, *, binary: bool = False) -> payload_t:
    return dict(version=1, bounds_xy=list(frame.bounds_xy), center_yx=list(frame.center_yx),
                science=frame.science if binary else frame.science.tolist(),
                weight=frame.weight if binary else frame.weight.tolist(),
                prediction=frame.prediction if binary else frame.prediction.tolist(),
                residual=frame.residual if binary else frame.residual.tolist())


def decode(payload: payload_t) -> frame_t:
    if set(payload) != {'version', 'bounds_xy', 'center_yx', 'science', 'weight', 'prediction', 'residual'} or payload['version'] != 1:
        raise ValueError('Unsupported MFSR forward diagnostics')
    bounds = tuple(payload['bounds_xy'])
    center = tuple(payload['center_yx'])
    if (len(bounds) != 4 or any(type(v) is not int for v in bounds) or len(center) != 2
            or not np.all(np.isfinite(center))):
        raise ValueError('Invalid MFSR diagnostic source coordinates')
    x0, x1, y0, y1 = bounds
    if min(x0, y0) < 0 or x1 < x0 or y1 < y0:
        raise ValueError('Invalid MFSR diagnostic bounds')
    values = []
    for key in ('science', 'weight', 'prediction', 'residual'):
        value = np.asarray(payload[key], dtype=float)
        # Binary payloads may be caller-owned; freezing evidence must not mutate them.
        if isinstance(payload[key], np.ndarray) and value.flags.writeable:
            value = value.copy()
        values.append(value)
    if any(v.shape != (y1-y0+1, x1-x0+1) or not np.all(np.isfinite(v)) for v in values) or np.any(values[1] < 0):
        raise ValueError('Invalid MFSR diagnostic arrays')
    if not np.allclose(values[3], (values[0]-values[2])*np.sqrt(values[1]), rtol=1e-12, atol=1e-12):
        raise ValueError('Saved MFSR residual differs from forward evidence')
    for value in values:
        value.setflags(write=False)
    return frame_t((x0, x1, y0, y1), (center[0], center[1]), *values)


def radial(image: np.ndarray, center_yx: tuple[float, float], scale: int, radius: int = 32) -> tuple[np.ndarray, np.ndarray]:
    y, x = np.indices(image.shape, dtype=float)
    bins = np.floor(np.hypot(y-center_yx[0], x-center_yx[1])/scale).astype(int)
    valid = np.isfinite(image) & (bins < radius)
    counts = np.bincount(bins[valid], minlength=radius)
    sums = np.bincount(bins[valid], weights=image[valid], minlength=radius)
    return np.arange(radius)+.5, np.divide(sums, counts, out=np.full(radius, np.nan), where=counts > 0)


def apertures(image: np.ndarray, center_yx: tuple[float, float], scale: int) -> tuple[tuple[int, float], ...]:
    y, x = np.indices(image.shape, dtype=float)
    distance = np.hypot(y-center_yx[0], x-center_yx[1])/scale
    return tuple((radius, float(np.sum(image[distance <= radius])/scale**2)) for radius in (2, 4, 8, 16, 32))
