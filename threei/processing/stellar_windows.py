"""Choose fitting support before optimization and extract native section context."""
from dataclasses import dataclass

import numpy as np

from threei.operation import checkpoint
from threei.processing.frame_data import prepared_frame_t
from threei.processing.psf_models import window_policy_t
from threei.processing.psf_sections import membership
from threei.source_geometry import geometry_t


@dataclass(frozen=True, slots=True)
class plan_t:
    radius: int
    available: bool
    reason: str


@dataclass(frozen=True, slots=True)
class context_t:
    science: np.ndarray
    variance: np.ndarray
    valid: np.ndarray


def plan(frame: prepared_frame_t, positions: np.ndarray, index: int,
         geometry: geometry_t | None, policy: window_policy_t) -> plan_t:
    candidate = tuple(positions[index])
    x, y = (int(round(value)) for value in candidate)
    height, width = frame.science.shape
    distances = np.max(np.abs(positions-positions[index]), axis=1)
    rejected = []
    for radius in ((32, 28, 24, 20) if policy == 'auto' else (32,)):
        checkpoint()
        region = np.s_[y-radius:y+radius+1, x-radius:x+radius+1]
        if x-radius < 0 or y-radius < 0 or x+radius >= width or y+radius >= height:
            reason = 'edge'
        elif geometry is not None and not membership(geometry, candidate, radius).contained:
            reason = 'stamp crosses section boundary or uncovered region'
        elif np.any((distances <= 2*radius+1) & (np.arange(len(positions)) != index)):
            reason = 'overlapping candidate stamps'
        elif not np.all(frame.valid_mask[region]) or not np.all(np.isfinite(frame.science[region])):
            reason = 'masked or nonfinite pixels'
        elif frame.variance is not None and not np.all(
                np.isfinite(frame.variance[region]) & (frame.variance[region] > 0)):
            reason = 'invalid or unknown variance'
        else:
            label = 'Auto' if policy == 'auto' else 'Fixed'
            return plan_t(radius, True, f'{label} {2*radius+1}; '+('; '.join(rejected) or 'full window admissible'))
        rejected.append(f'{2*radius+1}: {reason}')
    return plan_t(32, False, '; '.join(rejected) if policy == 'auto' else reason)


def context(frame: prepared_frame_t, candidate: tuple[float, float],
            geometry: geometry_t | None, variance: np.ndarray,
            saturation: float | None) -> context_t:
    """97px context, without borrowing pixels from other detector sections."""
    x, y = (int(round(value)) for value in candidate)
    height, width = frame.science.shape
    bounds = (0, width, 0, height)
    if geometry is not None:
        sections = [s.bounds_xy for s in geometry.sections
                    if s.bounds_xy[0] <= x < s.bounds_xy[1] and s.bounds_xy[2] <= y < s.bounds_xy[3]]
        if len(sections) != 1:
            raise ValueError('source section unavailable or ambiguous')
        bounds = sections[0]
    left, right, top, bottom = bounds
    x0, x1 = max(0, left, x-48), min(width, right, x+49)
    y0, y1 = max(0, top, y-48), min(height, bottom, y+49)
    src = np.s_[y0:y1, x0:x1]
    dst = np.s_[y0-y+48:y1-y+48, x0-x+48:x1-x+48]
    data = np.zeros((97, 97))
    var = np.ones((97, 97))
    valid = np.zeros((97, 97), dtype=bool)
    data[dst] = frame.science[src]
    var[dst] = frame.variance[src] if frame.variance is not None else float(variance[0, 0])
    valid[dst] = frame.valid_mask[src] & np.isfinite(data[dst]) & np.isfinite(var[dst]) & (var[dst] > 0)
    if saturation is not None:
        valid[dst] &= data[dst] < saturation
    return context_t(data, var, valid)
