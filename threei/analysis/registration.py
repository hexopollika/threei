"""Bounded translation consensus with uniqueness and competing-solution guards."""
from dataclasses import dataclass

import numpy as np
from scipy.ndimage import maximum_filter
from scipy.spatial import KDTree

from threei.operation import checkpoint


@dataclass(frozen=True, slots=True)
class policy_t:
    search_radius: float = 128.
    match_radius: float = 3.
    minimum_anchors: int = 4
    maximum_rms: float = 1.
    minimum_span: float = 50.


@dataclass(frozen=True, slots=True)
class pairs_t:
    observed: np.ndarray
    predicted: np.ndarray
    residuals: np.ndarray


@dataclass(frozen=True, slots=True)
class solution_t:
    shift_xy: tuple[float, float] | None
    anchor_count: int
    rms: float | None
    reason: str


def unique_pairs(observed: np.ndarray, predicted: np.ndarray,
                 shift: np.ndarray, radius: float) -> pairs_t:
    if not len(observed) or not len(predicted):
        return pairs_t(np.array([], dtype=int), np.array([], dtype=int), np.empty(0))
    distances, indices = KDTree(predicted).query(observed-shift, k=2)
    distances = np.asarray(distances)
    indices = np.asarray(indices, dtype=int)
    good = (distances[:, 0] <= radius) & (distances[:, 1] > radius)
    counts = np.bincount(indices[good, 0], minlength=len(predicted))
    good &= counts[indices[:, 0]] == 1
    rows = np.flatnonzero(good)
    return pairs_t(rows, indices[good, 0], distances[good, 0])


def solve(observed: np.ndarray, predicted: np.ndarray, policy: policy_t = policy_t()) -> solution_t:
    observed = np.asarray(observed, dtype=float).reshape(-1, 2)
    predicted = np.asarray(predicted, dtype=float).reshape(-1, 2)
    if (not np.all(np.isfinite(observed)) or not np.all(np.isfinite(predicted))
            or not 0 < policy.match_radius < policy.search_radius <= 256
            or policy.minimum_anchors < 4
            or not np.isfinite(policy.maximum_rms) or policy.maximum_rms <= 0
            or not np.isfinite(policy.minimum_span) or policy.minimum_span <= 0):
        raise ValueError("Invalid registration inputs or policy")
    if len(observed) < policy.minimum_anchors or len(predicted) < policy.minimum_anchors:
        return solution_t(None, 0, None, "Too few registration anchors")
    offsets = (observed[:, None, :]-predicted[None, :, :]).reshape(-1, 2)
    radius = policy.search_radius
    offsets = offsets[np.max(np.abs(offsets), axis=1) <= radius]
    bins = int(np.ceil(2*radius/2))
    histogram, xe, ye = np.histogram2d(offsets[:, 0], offsets[:, 1], bins=bins,
                                      range=[[-radius, radius], [-radius, radius]])
    # A local sum accommodates rounding/subpixel noise without imposing a fitted shift.
    from scipy.ndimage import uniform_filter
    votes = uniform_filter(histogram, size=3, mode="constant")*9
    maxima = (votes == maximum_filter(votes, size=5, mode="constant")) & (votes >= policy.minimum_anchors-1e-6)
    candidates = np.column_stack(np.nonzero(maxima))
    candidates = sorted(candidates, key=lambda p: -votes[p[0], p[1]])[:32]
    solutions = []
    for px, py in candidates:
        checkpoint("Checking astrometric translation hypotheses…")
        shift = np.array([(xe[px]+xe[px+1])/2, (ye[py]+ye[py+1])/2])
        for _ in range(4):
            pairs = unique_pairs(observed, predicted, shift, policy.match_radius)
            if len(pairs.observed) < policy.minimum_anchors:
                break
            shift = np.median(observed[pairs.observed]-predicted[pairs.predicted], axis=0)
        pairs = unique_pairs(observed, predicted, shift, policy.match_radius)
        n = len(pairs.observed)
        if n < policy.minimum_anchors or np.max(np.abs(shift)) > radius:
            continue
        rms = float(np.sqrt(np.mean(pairs.residuals**2)))
        span = float(np.linalg.norm(np.ptp(observed[pairs.observed], axis=0)))
        delta = observed[pairs.observed]-predicted[pairs.predicted]
        loo = max(float(np.linalg.norm(v-np.median(np.delete(delta, i, axis=0), axis=0)))
                  for i, v in enumerate(delta))
        if rms > policy.maximum_rms or span < policy.minimum_span or loo > policy.match_radius:
            continue
        if any(np.linalg.norm(shift-s[2]) < policy.match_radius for s in solutions):
            continue
        solutions.append((n, rms, shift))
    if not solutions:
        return solution_t(None, 0, None, "No stable translation consensus")
    solutions.sort(key=lambda value: (-value[0], value[1]))
    count, rms, shift = solutions[0]
    if any(n >= max(policy.minimum_anchors, .6*count)
           and np.linalg.norm(other-shift) > 2*policy.match_radius for n, _, other in solutions[1:]):
        return solution_t(None, count, rms, "Ambiguous competing translations")
    return solution_t((float(shift[0]), float(shift[1])), count, rms, "Provisional; independent validation required")
