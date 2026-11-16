"""Evaluator-owned exact reuse of two trail CDF differences."""
from dataclasses import dataclass

import numpy as np
from scipy.special import stdtr


@dataclass(frozen=True)
class entry_t:
    degrees: float
    plus: np.ndarray
    minus: np.ndarray
    difference: np.ndarray


class cdf_t:
    """Two components at most; independent of other fits and evaluators."""

    def __init__(self):
        self._entries: list[entry_t] = []

    def __call__(self, degrees: float, plus: np.ndarray, minus: np.ndarray) -> np.ndarray:
        for index, entry in enumerate(self._entries):
            if (degrees == entry.degrees and np.array_equal(plus, entry.plus)
                    and np.array_equal(minus, entry.minus)):
                self._entries.append(self._entries.pop(index))
                return entry.difference
        difference = stdtr(degrees, plus)-stdtr(degrees, minus)
        difference.setflags(write=False)
        self._entries.append(entry_t(degrees, plus.copy(), minus.copy(), difference))
        if len(self._entries) > 2:
            self._entries.pop(0)
        return difference
