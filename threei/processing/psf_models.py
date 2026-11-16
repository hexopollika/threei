"""Contracts for stellar diagnostics and guarded legacy Gaussian PSF estimation."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

import numpy as np

from threei.processing.frame_data import parameter_origin_t, sampled_psf_t

MAXIMUM_DISPLACEMENT = 32.0
diagnostic_model_t = Literal['moffat', 'gaussian']
window_policy_t = Literal['fixed65', 'auto']


@dataclass(frozen=True, slots=True)
class tracking_t:
    """Full exposure displacements (x, y) on the input array, in pixels.

    Explicit zeros assert no motion. These are not sky rates or inferred headers.
    Constant linear motion and the same optical PSF for stars/target are assumed.
    """

    stars_xy: tuple[float, float]
    target_xy: tuple[float, float]
    origin: parameter_origin_t


@dataclass(frozen=True, slots=True)
class estimation_policy_t:
    radius: int = 15
    minimum_stars: int = 3
    saturation: float | None = None  # Same domain as the supplied science array.
    minimum_snr: float = 20.0
    maximum_relative_rms: float = 0.05
    maximum_covariance_scatter: float = 0.25


@dataclass(frozen=True, slots=True)
class profile_shape_t:
    """Gaussian component widths in input pixels, angle +x toward +y modulo 180.

    No celestial orientation is implied. Near-circular fits have no stable angle.
    With explicit tracking these widths describe the Gaussian before convolution.
    """

    fwhm_minor: float
    fwhm_major: float
    angle_deg: float | None


@dataclass(frozen=True, slots=True)
class profile_preview_t:
    science: np.ndarray
    model: np.ndarray | None = None
    residual: np.ndarray | None = None  # science - model, original signal units.


@dataclass(frozen=True, slots=True)
class fitted_profile_t:
    """Descriptive stellar fit; never a target kernel or a tracking measurement."""

    numerical_status: str
    shape_status: str
    reduced_chi2: float
    flux_snr: float | None
    core_sigma_px: float  # Gaussian sigma; for Moffat gamma/sqrt(2*beta), NOT RMS width.
    extent_px: float  # Trail length, or Gaussian major sigma.
    angle_deg: float
    preview: profile_preview_t
    beta: float | None = None
    beta_error: float | None = None
    aperture_fraction: float | None = None
    parameters: tuple[float, ...] | None = None


@dataclass(frozen=True, slots=True)
class stability_t:
    status: Literal['consistent', 'changed', 'not assessed']
    reason: str
    distance2: float | None = None
    limit: float = 13.276704135987622  # nominal chi-square df=4, 99%; informational.


@dataclass(frozen=True, slots=True)
class surroundings_t:
    complete: bool
    valid_fraction: float
    peak: float
    tiles: int
    tile_max: float | None
    tile_limit: float | None
    outlier: bool
    structured: bool
    science: np.ndarray
    valid: np.ndarray
    normalized_residual: np.ndarray


@dataclass(frozen=True, slots=True)
class assessment_t:
    stability: stability_t
    surroundings: surroundings_t | None = None
    surroundings_reason: str = 'not assessed'


@dataclass(frozen=True, slots=True)
class trail_diagnostics_t:
    reason: str
    radius: int = 32
    noise_source: str = ''
    trail: fitted_profile_t | None = None
    gaussian: fitted_profile_t | None = None
    delta_bic: float | None = None  # Positive favours trail; equal parameter counts.
    moffat: fitted_profile_t | None = None
    moffat_delta_bic: float | None = None  # Gaussian trail BIC minus Moffat trail BIC.
    window_reason: str = 'Fixed 65'
    assessment: assessment_t | None = None


@dataclass(frozen=True, slots=True)
class star_fit_t:
    candidate_xy: tuple[float, float]
    accepted: bool
    reason: str
    covariance: np.ndarray | None = None
    relative_rms: float | None = None
    snr: float | None = None
    shape: profile_shape_t | None = None
    preview: profile_preview_t | None = None
    centroid_xy: tuple[float, float] | None = None
    trail_diagnostics: trail_diagnostics_t | None = None


@dataclass(frozen=True, slots=True)
class estimation_result_t:
    stars: tuple[star_fit_t, ...]
    psf: sampled_psf_t | None
    limitations: tuple[str, ...]
    diagnostic_model: diagnostic_model_t = 'gaussian'  # Historical results retain their model.
