"""MAGS v3 contracts. Scores are heuristic evidence, not probabilities."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

import numpy as np


@dataclass(frozen=True, slots=True)
class analysis_config_t:
    angle_span_deg: float = 6.0
    threshold_sigma: float = 3.0


@dataclass(frozen=True, slots=True)
class presentation_config_t:
    mode: Literal["highlight", "suppress"] = "highlight"
    strength: float = 0.7


@dataclass(frozen=True, slots=True)
class diagnostic_t:
    classic: np.ndarray
    # 0: unmarked, 1: suspected ghost only, 2: overlap, 3: uncertain.
    classes: np.ndarray
    source: np.ndarray
    ghost: np.ndarray
    threshold: float
    metadata: dict[str, object]


@dataclass(frozen=True, slots=True)
class result_t:
    image: np.ndarray
    diagnostic: diagnostic_t
    suppression: np.ndarray
    metadata: dict[str, object]
