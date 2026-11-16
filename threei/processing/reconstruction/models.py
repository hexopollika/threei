"""Reconstruction inputs and saved diagnostic evidence."""
from dataclasses import dataclass
from typing import Literal

import numpy as np

from threei.processing.psf_motion import motion_t


@dataclass(frozen=True, slots=True)
class options_t:
    enabled: bool = False
    motion: Literal['fixed', 'refine'] = 'fixed'
    equinox_jyear: float | None = None
    export_common: bool = False
    extended_search: bool = False


@dataclass(frozen=True, slots=True)
class anchor_t:
    source_id: str
    section: int
    science: np.ndarray
    variance: np.ndarray
    initial: tuple[float, ...]
    position_xy: tuple[float, float] | None = None


@dataclass(frozen=True, slots=True)
class validation_t:
    source_id: str
    section: int
    passed: bool
    numerical_valid: bool
    peak: float
    reduced_chi2: float
    core_mse: float
    residual: np.ndarray


@dataclass(frozen=True, slots=True)
class search_candidate_t:
    label: str
    chi2: float
    valid: bool


@dataclass(frozen=True, slots=True)
class search_t:
    """Original-window candidate costs before optional motion refinement."""
    status: Literal['complete', 'unavailable', 'partial']
    reason: str
    candidates: tuple[search_candidate_t, ...]
    selected: int


@dataclass(frozen=True, slots=True)
class fit_t:
    shape: tuple[float, ...]
    nuisance: tuple[tuple[float, ...], ...]
    length: float
    angle: float
    valid: bool
    chi2: float
    training: tuple[str, ...]
    search: search_t | None = None


@dataclass(frozen=True, slots=True)
class fold_t:
    section: int | None
    fold: int
    fit: fit_t
    validation: tuple[validation_t, ...]
    stationary: np.ndarray


@dataclass(frozen=True, slots=True)
class support_t:
    positions_xy: tuple[tuple[float, float], ...]
    target_xy: tuple[float, float] | None
    status: Literal['interpolation', 'extrapolation', 'insufficient']
    distance_px: float | None


@dataclass(frozen=True, slots=True)
class model_t:
    fit: fit_t
    kernel: np.ndarray
    energy129: float
    energy257: float
    support: support_t


@dataclass(frozen=True, slots=True)
class result_t:
    motion: motion_t | None
    folds: tuple[fold_t, ...]
    notes: tuple[str, ...]
    sections: tuple[int, ...]
    common: model_t | None = None


def validate_options(options: options_t) -> None:
    if type(options.extended_search) is not bool:
        raise ValueError('Invalid extended PSF search option')
    if type(options.export_common) is not bool or (options.export_common and not options.enabled):
        raise ValueError('Common PSF export requires reconstruction')
    if options.motion not in ('fixed', 'refine') or (options.equinox_jyear is not None and
            (not np.isfinite(options.equinox_jyear) or not 1800 <= options.equinox_jyear <= 2200)):
        raise ValueError('Invalid reconstruction options')
