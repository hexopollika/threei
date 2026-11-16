"""Fit vetted star candidates; never infer comet PSF from unknown tracking.

The experimental model is a pixel-integrated elliptical Gaussian convolved with
known constant linear motion. It is not an empirical PSF or a Moffat wing model.
"""
from __future__ import annotations

from dataclasses import replace

import numpy as np
from scipy.optimize import least_squares

from threei.source_geometry import geometry_t
from threei.processing.psf_sections import membership
from threei.operation import checkpoint
from threei.processing.frame_data import (
    parameter_origin_t, prepared_frame_t, sampled_psf_t,
)
from threei.processing.psf_models import (
    estimation_policy_t, estimation_result_t, star_fit_t, tracking_t,
    profile_preview_t, profile_shape_t,
)


def _profile(grid: np.ndarray, covariance: np.ndarray, trail: tuple[float, float]) -> np.ndarray:
    # Midpoint quadrature: 3x3 pixel integration, <= 0.25 px motion steps.
    count = max(1, int(np.ceil(np.hypot(*trail) * 4)))
    inverse = np.linalg.inv(covariance)
    profile = np.zeros(grid.shape[1:])
    for step in range(count):
        checkpoint()
        offset = ((step + 0.5) / count - 0.5) * np.asarray(trail)
        for dx in (-1 / 3, 0.0, 1 / 3):
            for dy in (-1 / 3, 0.0, 1 / 3):
                shifted = grid - (offset + (dx, dy))[:, None, None]
                exponent = np.einsum('i...,ij,j...->...', shifted, inverse, shifted)
                profile += np.exp(-0.5 * exponent)
    return profile / (count * 9)


def _covariance(parameters: np.ndarray) -> np.ndarray:
    sx, sy, correlation = parameters[4:7]
    return np.array([[sx * sx, correlation * sx * sy],
                     [correlation * sx * sy, sy * sy]])


def _preview(data: np.ndarray, model: np.ndarray | None = None) -> profile_preview_t:
    science = np.array(data, dtype=float, copy=True)
    science.setflags(write=False)
    if model is None:
        return profile_preview_t(science)
    model = np.array(model, dtype=float, copy=True)
    residual = science - model
    model.setflags(write=False)
    residual.setflags(write=False)
    return profile_preview_t(science, model, residual)


def measure_shape(covariance: np.ndarray) -> profile_shape_t:
    """Gaussian FWHM along principal axes; image-coordinate orientation only."""
    covariance = np.asarray(covariance, dtype=float)
    if (covariance.shape != (2, 2) or not np.all(np.isfinite(covariance))
            or not np.allclose(covariance, covariance.T)):
        raise ValueError('A finite symmetric 2x2 covariance is required')
    values, vectors = np.linalg.eigh(covariance)
    if np.min(values) <= 0:
        raise ValueError('Covariance must be positive definite')
    widths = np.sqrt(values) * np.sqrt(8 * np.log(2))
    angle = None
    if widths[1] / widths[0] > 1.01:
        angle = float(np.degrees(np.arctan2(vectors[1, 1], vectors[0, 1])) % 180)
    return profile_shape_t(float(widths[0]), float(widths[1]), angle)


def _fit_star(frame: prepared_frame_t, candidate: tuple[float, float],
              policy: estimation_policy_t, trail: tuple[float, float]) -> star_fit_t:
    x, y = (int(round(value)) for value in candidate)
    radius = policy.radius
    height, width = frame.science.shape
    region = np.s_[max(0, y-radius):max(0, min(y+radius+1, height)),
                   max(0, x-radius):max(0, min(x+radius+1, width))]
    data = np.asarray(frame.science[region], dtype=float)
    preview = _preview(data)
    if x - radius < 0 or y - radius < 0 or x + radius >= width or y + radius >= height:
        return star_fit_t(candidate, False, 'edge', preview=preview)
    if not np.all(frame.valid_mask[region]) or not np.all(np.isfinite(data)):
        return star_fit_t(candidate, False, 'masked or nonfinite pixels', preview=preview)
    if policy.saturation is not None and np.max(data) >= policy.saturation:
        return star_fit_t(candidate, False, 'saturated', preview=preview)
    yy, xx = np.mgrid[-radius:radius+1, -radius:radius+1]
    grid = np.asarray([xx, yy], dtype=float)
    border = np.maximum(np.abs(xx), np.abs(yy)) >= radius - 2
    background = float(np.median(data[border]))
    amplitude = float(np.max(data) - background)
    if amplitude <= 0:
        return star_fit_t(candidate, False, 'no positive signal', preview=preview)
    noise = float(1.4826 * np.median(np.abs(data[border] - background)))
    if frame.variance is not None:
        variance = np.asarray(frame.variance[region], dtype=float)
        if not np.all(np.isfinite(variance) & (variance > 0)):
            return star_fit_t(candidate, False, 'invalid variance', preview=preview)
        noise = float(np.sqrt(np.median(variance)))
        weight = np.sqrt(variance) / amplitude
    else:
        weight = np.ones_like(data)
    if noise <= 0 or amplitude / noise < policy.minimum_snr:
        return star_fit_t(candidate, False, 'noise unknown or low SNR', preview=preview)
    normalized = (data - background) / amplitude

    def residual(parameters: np.ndarray) -> np.ndarray:
        checkpoint()
        centered = grid - parameters[2:4, None, None]
        model = parameters[0] + parameters[1] * _profile(centered, _covariance(parameters), trail)
        return ((model - normalized) / weight).ravel()

    fit = least_squares(
        residual, [0, 1, candidate[0]-x, candidate[1]-y, 2, 2, 0],
        bounds=([-2, 0, -2, -2, 0.6, 0.6, -0.95],
                [2, 100, 2, 2, radius/3, radius/3, 0.95]),
        max_nfev=150,
    )
    if not fit.success or np.any(fit.active_mask):
        return star_fit_t(candidate, False, 'fit failed or reached bounds', preview=preview)
    covariance = _covariance(fit.x)
    covariance.setflags(write=False)
    shape = measure_shape(covariance)
    errors = residual(fit.x).reshape(data.shape) * weight
    rms = float(np.sqrt(np.mean(errors ** 2)))
    preview = _preview(data, data + errors * amplitude)
    # The whole model must fit the stamp; do not normalize away truncated wings.
    extent = 4 * np.sqrt(np.diag(covariance)) + np.abs(trail) / 2 + np.abs(fit.x[2:4]) + 0.5
    if np.any(extent > radius):
        return star_fit_t(candidate, False, 'profile truncated', covariance, rms,
                          amplitude / noise, shape, preview)
    # A single cosmic ray can be diluted by the many background pixels in RMS.
    peak_limit = max(3 * policy.maximum_relative_rms, 8 * noise / amplitude)
    accepted = bool(rms <= policy.maximum_relative_rms and np.max(np.abs(errors)) <= peak_limit)
    return star_fit_t(candidate, accepted, 'accepted' if accepted else 'model residual too large',
                      covariance, rms, amplitude / noise, shape, preview,
                      (float(x+fit.x[2]), float(y+fit.x[3])))


def estimate_psf(frame: prepared_frame_t, candidates_xy: tuple[tuple[float, float], ...],
                 policy: estimation_policy_t = estimation_policy_t(),
                 tracking: tracking_t | None = None,
                 geometry: geometry_t | None = None) -> estimation_result_t:
    """Return diagnostics and, only with explicit evidence, an approximate PSF.

    Candidates are supplied by a caller, not identified as stars by this API.
    Overlapping stamps are rejected; fewer independent stars or inconsistent
    covariances prevent a frame-wide PSF. Inputs are never changed.
    """
    checkpoint('Estimating PSF')
    if (frame.science.ndim != 2 or np.iscomplexobj(frame.science)
            or frame.valid_mask.shape != frame.science.shape
            or frame.valid_mask.dtype != np.bool_
            or (frame.variance is not None and frame.variance.shape != frame.science.shape)):
        raise ValueError('PSF requires real 2D science and matching mask/variance')
    if (not isinstance(policy.radius, int) or policy.radius < 8
            or not isinstance(policy.minimum_stars, int) or policy.minimum_stars < 3):
        raise ValueError('PSF requires radius >= 8 and minimum_stars >= 3')
    thresholds = (policy.minimum_snr, policy.maximum_relative_rms, policy.maximum_covariance_scatter)
    if not all(np.isfinite(value) and value > 0 for value in thresholds):
        raise ValueError('PSF thresholds must be finite and positive')
    if policy.saturation is not None and not np.isfinite(policy.saturation):
        raise ValueError('Saturation must be finite in the input signal domain')
    positions = np.asarray(candidates_xy, dtype=float)
    if positions.size and (positions.ndim != 2 or positions.shape[1] != 2
                           or not np.all(np.isfinite(positions))):
        raise ValueError('Candidates must be finite (x, y) pairs')
    if geometry is not None and geometry.shape_yx != frame.science.shape:
        raise ValueError('PSF section geometry differs from source shape')
    trail = (0.0, 0.0)
    limitations = ['Experimental Gaussian model; no empirical wings or spatial PSF map.']
    if tracking is not None:
        motions = np.asarray([tracking.stars_xy, tracking.target_xy], dtype=float)
        if motions.shape != (2, 2) or not np.all(np.isfinite(motions)):
            raise ValueError('Tracking requires finite pixel displacement pairs')
        if np.any(np.linalg.norm(motions, axis=1) > policy.radius):
            raise ValueError('Tracking displacement too long for the fitting stamp')
        if not tracking.origin.description.strip():
            raise ValueError('Tracking requires provenance')
        trail = tracking.stars_xy
    else:
        limitations.append('Tracking unknown: fits describe stellar profiles only; target PSF unavailable.')
    if policy.saturation is None:
        limitations.append('Saturation threshold unknown: target PSF unavailable.')
    fits = []
    for index, candidate in enumerate(candidates_xy):
        checkpoint('Fitting stars', index, len(candidates_xy), 'stars')
        distances = np.max(np.abs(positions - candidate), axis=1)
        if np.any((distances <= 2 * policy.radius + 1) & (np.arange(len(positions)) != index)):
            x, y = (int(round(value)) for value in candidate)
            radius = policy.radius
            data = frame.science[max(0, y-radius):max(0, min(y+radius+1, frame.science.shape[0])),
                                 max(0, x-radius):max(0, min(x+radius+1, frame.science.shape[1]))]
            fits.append(star_fit_t(candidate, False, 'overlapping candidate stamps', preview=_preview(data)))
        else:
            fits.append(_fit_star(frame, candidate, policy, trail))
    if geometry is not None:
        fits = [replace(fit, accepted=False, reason='stamp crosses section boundary or uncovered region')
                if not membership(geometry, fit.candidate_xy, policy.radius).contained else fit
                for fit in fits]
    covariances = [fit.covariance for fit in fits if fit.accepted and fit.covariance is not None]
    psf = None
    if len(covariances) < policy.minimum_stars:
        limitations.append('Too few independent accepted stars: target PSF unavailable.')
    else:
        mean = np.mean(covariances, axis=0)
        scatter = max(float(np.linalg.norm(cov - mean) / np.linalg.norm(mean)) for cov in covariances)
        if scatter > policy.maximum_covariance_scatter:
            limitations.append('Inconsistent star profiles: spatially constant target PSF unavailable.')
        elif tracking is not None and policy.saturation is not None:
            extent = 5 * np.sqrt(np.max(np.linalg.eigvalsh(mean))) + np.hypot(*tracking.target_xy) / 2 + 1
            radius = int(np.ceil(extent))
            yy, xx = np.mgrid[-radius:radius+1, -radius:radius+1]
            kernel = _profile(np.asarray([xx, yy], dtype=float), mean, tracking.target_xy)
            kernel /= kernel.sum()
            kernel.setflags(write=False)
            psf = sampled_psf_t(
                kernel=kernel,
                origin=parameter_origin_t('estimated',
                    f'Gaussian fits to {len(covariances)} stars; tracking '
                    f'{tracking.origin.kind}: {tracking.origin.description}; '
                    f'star/target displacement px={tracking.stars_xy}/{tracking.target_xy}; '
                    f'saturation={policy.saturation}; covariance scatter={scatter:.4g}'),
                assessment='Experimental constant Gaussian plus specified linear motion; '
                           'pixel integrated. Fit agreement does not establish physical PSF accuracy.',
            )
    checkpoint('PSF diagnostics complete', len(fits), len(fits), 'stars')
    return estimation_result_t(tuple(fits), psf, tuple(limitations))
