"""Moffat and Gaussian stellar diagnostics on native SCI; no target PSF inference."""
from dataclasses import replace
from functools import partial

import numpy as np

from threei.operation import checkpoint
from threei.source_geometry import geometry_t
from threei.processing.frame_data import prepared_frame_t
from threei.processing.psf_models import (
    estimation_result_t, trail_diagnostics_t, diagnostic_model_t, window_policy_t, assessment_t, stability_t,
)
from threei.processing.stellar_runtime import run
from threei.processing.stellar_fitting import fit
from threei.processing.stellar_windows import plan, context
from threei.processing.stellar_assessment import assess


def _compare(frame: prepared_frame_t, positions: np.ndarray, index: int,
             saturation: float | None, geometry: geometry_t | None,
             diagnostic_model: diagnostic_model_t, window_policy: window_policy_t) -> trail_diagnostics_t:
    candidate = tuple(positions[index])
    x, y = (int(round(value)) for value in candidate)
    window = plan(frame, positions, index, geometry, window_policy)
    if not window.available:
        return trail_diagnostics_t(window.reason, window_reason=window.reason)
    radius = window.radius
    region = np.s_[y-radius:y+radius+1, x-radius:x+radius+1]
    data = np.array(frame.science[region], dtype=float, copy=True)
    if saturation is not None and np.max(data) >= saturation:
        return trail_diagnostics_t('saturated', radius=radius, window_reason=window.reason)
    if frame.variance is not None:
        variance = np.asarray(frame.variance[region], dtype=float)
        source = 'supplied VAR (diagonal; accuracy not established)'
    else:
        yy, xx = np.indices(data.shape, dtype=float) - radius
        edge = np.maximum(abs(xx), abs(yy)) >= radius-3
        design = np.stack([np.ones_like(xx), xx, yy], axis=-1)
        plane = np.linalg.lstsq(design[edge], data[edge], rcond=None)[0]
        residual = data[edge] - design[edge] @ plane
        noise = float(1.4826*np.median(abs(residual-np.median(residual))))
        variance = np.full(data.shape, noise**2)
        source = 'estimated border noise (constant; source shot noise unknown)'
    if not np.all(np.isfinite(variance) & (variance > 0)):
        return trail_diagnostics_t('invalid or unknown variance', radius=radius, noise_source=source, window_reason=window.reason)
    try:
        trail, initial = fit(data, variance, 'trail', radius=radius)
        gaussian, _ = fit(data, variance, 'gaussian', radius=radius)
        moffat = None
        if diagnostic_model == 'moffat':
            # A converged Gaussian trail supplies starts only, never a fallback result.
            moffat, parameters = fit(data, variance, 'moffat', initial if trail.numerical_status == 'converged' else None, radius=radius)
    except (ValueError, FloatingPointError, np.linalg.LinAlgError):
        return trail_diagnostics_t('numerical failure', radius=radius, noise_source=source, window_reason=window.reason)
    assessment = None
    if moffat is not None:
        try:
            neighbourhood = context(frame, candidate, geometry, variance, saturation)
            assessment = assess(neighbourhood, radius, moffat, parameters)
        except (ValueError, FloatingPointError, np.linalg.LinAlgError) as exc:
            assessment = assessment_t(stability_t('not assessed', str(exc)), surroundings_reason=str(exc))
    delta = None
    if trail.numerical_status == gaussian.numerical_status == 'converged':
        delta = (gaussian.reduced_chi2-trail.reduced_chi2)*(data.size-9)
    moffat_delta = None
    if moffat is not None and trail.numerical_status == moffat.numerical_status == 'converged':
        moffat_delta = (trail.reduced_chi2*(data.size-9) - moffat.reduced_chi2*(data.size-10)
                        - np.log(data.size))
    return trail_diagnostics_t('Stellar shapes only; target PSF not inferred.',
                               radius, source, trail, gaussian, delta, moffat, moffat_delta, window.reason, assessment)


def diagnose(frame: prepared_frame_t, estimation: estimation_result_t,
             saturation: float | None, geometry: geometry_t | None,
             diagnostic_model: diagnostic_model_t = 'moffat',
             window_policy: window_policy_t = 'fixed65') -> estimation_result_t:
    """Retain original Gaussian fits; Moffat mode never returns a target kernel."""
    if window_policy not in ('fixed65', 'auto'):
        raise ValueError('Unknown stellar window policy')
    effective_window = window_policy if diagnostic_model == 'moffat' else 'fixed65'
    positions = np.asarray([star.candidate_xy for star in estimation.stars], dtype=float)
    stage = 'Fitting Moffat profiles and checking windows' if diagnostic_model == 'moffat' else 'Comparing Gaussian profiles'
    compare = partial(_compare, frame, positions, saturation=saturation,
                      geometry=geometry, diagnostic_model=diagnostic_model, window_policy=effective_window)
    comparisons = run(compare, len(positions), stage, parallel=diagnostic_model == 'moffat')
    stars = [replace(star, trail_diagnostics=comparison)
             for star, comparison in zip(estimation.stars, comparisons)]
    checkpoint('Stellar comparison complete', len(stars), len(stars), 'stars')
    limitations = estimation.limitations if diagnostic_model == 'gaussian' else (
        'Model: Moffat + trail; accepted profiles pass descriptive checks only.',
        'Moffat target PSF unavailable: target motion and a shared local kernel are not established.',)
    return replace(estimation, stars=tuple(stars), diagnostic_model=diagnostic_model,
                   psf=estimation.psf if diagnostic_model == 'gaussian' else None,
                   limitations=limitations + ('Trail fitting does not determine target motion.',))
