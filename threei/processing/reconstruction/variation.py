"""Descriptive variation of saved stationary kernels across training folds."""
from dataclasses import dataclass

import numpy as np

from threei.processing.reconstruction.models import fold_t, result_t


@dataclass(frozen=True, slots=True)
class comparison_t:
    section: int | None
    training_counts: tuple[int | None, int | None]
    relative_difference: float | None
    reason: str


def _normalized(kernel: np.ndarray) -> np.ndarray | None:
    if (kernel.shape != (65, 65) or np.iscomplexobj(kernel)
            or not np.all(np.isfinite(kernel) & (kernel >= 0))):
        return None
    with np.errstate(over='ignore'):
        total = float(kernel.sum())
    if not np.isfinite(total) or total <= 0:
        return None
    return kernel / total


def _comparison(section: int | None, folds: tuple[fold_t, ...]) -> comparison_t:
    left = [fold for fold in folds if fold.fold == 0]
    right = [fold for fold in folds if fold.fold == 1]
    counts = (len(left[0].fit.training) if len(left) == 1 else None,
              len(right[0].fit.training) if len(right) == 1 else None)
    reason = ''
    difference = None
    if len(folds) != 2 or len(left) != 1 or len(right) != 1:
        reason = 'Insufficient data: two distinct folds required'
    elif not left[0].fit.valid or not right[0].fit.valid:
        reason = 'Fit failed: one or both folds are numerically invalid'
    elif not all(counts):
        reason = 'Insufficient data: empty training set'
    elif set(left[0].fit.training) == set(right[0].fit.training):
        reason = 'Insufficient data: identical training sets'
    else:
        first = _normalized(left[0].stationary)
        second = _normalized(right[0].stationary)
        if first is None or second is None:
            reason = 'Unavailable: finite nonnegative 65 x 65 kernels with positive sums required'
        else:
            difference = float(2*np.linalg.norm(first-second) /
                               (np.linalg.norm(first)+np.linalg.norm(second)))
            if any(count == 1 for count in counts):
                reason = 'Single-star training; limited spatial evidence'
            elif set(left[0].fit.training) & set(right[0].fit.training):
                reason = 'Overlapping training sets; correlated comparison'
    return comparison_t(section, counts, difference, reason)


def compare(result: result_t) -> tuple[comparison_t, ...]:
    """Compare each saved fold pair without fitting, mutation or readiness changes."""
    return tuple(_comparison(section, tuple(fold for fold in result.folds if fold.section == section))
                 for section in (None, *result.sections))
