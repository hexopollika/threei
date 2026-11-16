"""Native-grid stellar model and bounded nonlinear fitting."""
from typing import Literal

import numpy as np
from scipy.optimize import least_squares
from scipy.special import ndtr, stdtr, gammaln

from threei.operation import checkpoint
from threei.processing.psf_models import MAXIMUM_DISPLACEMENT, fitted_profile_t, profile_preview_t


model_t = Literal['trail', 'gaussian', 'moffat']


class evaluator_t:
    """Per-fit geometry and last unit profile; no shared mutable cache.

    Background and flux do not change the unit profile. Reusing it preserves
    the original arithmetic and subpixel integration during finite differences.
    """

    def __init__(self, grid: np.ndarray, kind: model_t):
        self._xx, self._yy = grid.copy()
        offsets = (np.arange(3) + .5) / 3 - .5
        oy, ox = np.meshgrid(offsets, offsets)
        self._sample_x = self._xx[None] + ox.ravel()[:, None, None]
        self._sample_y = self._yy[None] + oy.ravel()[:, None, None]
        self._kind = kind
        self._shape_parameters: np.ndarray | None = None
        self._unit_profile: np.ndarray | None = None

    def __call__(self, parameters: np.ndarray) -> np.ndarray:
        if (self._unit_profile is None or self._shape_parameters is None
                or not np.array_equal(parameters[4:], self._shape_parameters)):
            self._unit_profile = self._profile(parameters)
            self._shape_parameters = parameters[4:].copy()
        return (parameters[0] + parameters[1]*self._xx + parameters[2]*self._yy
                + parameters[3]*self._unit_profile)

    def _profile(self, parameters: np.ndarray) -> np.ndarray:
        dx = self._sample_x - parameters[4]
        dy = self._sample_y - parameters[5]
        cosine, sine = np.cos(parameters[8]), np.sin(parameters[8])
        u, v = dx*cosine + dy*sine, -dx*sine + dy*cosine
        width, extent = parameters[6:8]
        if self._kind == 'moffat':
            beta = parameters[9]
            gamma = width*np.sqrt(2*beta)
            a = 1+(v/gamma)**2
            degrees = 2*beta-1
            scale = gamma*np.sqrt(a)
            integral = np.exp(.5*np.log(np.pi)+gammaln(beta-.5)-gammaln(beta))*scale*a**(-beta)
            core = (beta-1)/(np.pi*gamma**2)*integral/extent
            core *= (stdtr(degrees, np.sqrt(degrees)*(u+extent/2)/scale)
                     - stdtr(degrees, np.sqrt(degrees)*(u-extent/2)/scale))
        elif self._kind == 'trail':
            core = np.exp(-.5*(v/width)**2) / (np.sqrt(2*np.pi)*width)
            core *= (ndtr((u+extent/2)/width) - ndtr((u-extent/2)/width)) / extent
        else:
            core = np.exp(-.5*((u/extent)**2 + (v/width)**2)) / (2*np.pi*width*extent)
        return core.mean(axis=0)


def model(parameters: np.ndarray, grid: np.ndarray, kind: model_t) -> np.ndarray:
    return evaluator_t(grid, kind)(parameters)


def fit(data: np.ndarray, variance: np.ndarray, kind: model_t,
         initial: np.ndarray | None = None, *, radius: int = 32) -> tuple[fitted_profile_t, np.ndarray]:
    yy, xx = np.indices(data.shape, dtype=float) - radius
    grid = np.array([xx, yy])
    evaluate = evaluator_t(grid, kind)
    border = np.maximum(abs(xx), abs(yy)) >= radius-3
    sky = float(np.median(data[border]))
    weights = np.maximum(data-sky, 0) * (np.hypot(xx, yy) < 20)
    total = max(float(weights.sum()), 1e-12)
    covariance = np.array([[(weights*xx*xx).sum(), (weights*xx*yy).sum()],
                           [(weights*xx*yy).sum(), (weights*yy*yy).sum()]]) / total
    eigenvalues, vectors = np.linalg.eigh(covariance)
    angle = float(np.arctan2(vectors[1, -1], vectors[0, -1]))
    width = float(np.clip(np.sqrt(max(eigenvalues[0], 1)), 1, 5))
    major = float(np.clip(np.sqrt(max(eigenvalues[1], 1)), 1, 10))
    length = float(np.clip(np.sqrt(max(12*(eigenvalues[1]-eigenvalues[0]), 4)), 2, 28))
    starts = [[sky, 0, 0, total, 0, 0, width, extent, angle]
              for extent in ((length, 12., 20.) if kind != 'gaussian' else (major,))]
    lower = [-np.inf, -np.inf, -np.inf, 0, -3, -3, .5, .5 if kind == 'gaussian' else .1, -2*np.pi]
    upper = [np.inf, np.inf, np.inf, np.inf, 3, 3, 12,
             12 if kind == 'gaussian' else MAXIMUM_DISPLACEMENT, 2*np.pi]
    if kind == 'moffat':
        starts = ([initial.tolist()+[beta] for beta in (2.5, 8.)] if initial is not None else
                  [start+[beta] for start, beta in zip(starts, (2.5, 8., 2.5))])
        lower.append(1.2)
        upper.append(20.)
    noise = np.sqrt(variance)

    def residual(parameters: np.ndarray) -> np.ndarray:
        checkpoint()
        return ((evaluate(parameters)-data)/noise).ravel()

    results: list[tuple[bool, float, fitted_profile_t, np.ndarray]] = []
    for start in starts:
        fitted = least_squares(
            residual, start, bounds=(lower, upper), x_scale='jac', max_nfev=250 if kind == 'moffat' else 180,
        )
        parameters = fitted.x
        chi2 = float(fitted.fun @ fitted.fun)
        scales = np.linalg.norm(fitted.jac, axis=0)
        normalized = fitted.jac / np.maximum(scales, 1e-30)
        _, singular, vectors_parameters = np.linalg.svd(normalized, full_matrices=False)
        full_rank = singular[-1] > 1e-8*singular[0]
        if not fitted.success:
            status = 'iteration limit reached' if fitted.status == 0 else 'solver did not converge'
        elif np.any(fitted.active_mask):
            names = ['background', 'background X', 'background Y', 'flux', 'center X', 'center Y',
                     'core width', 'major sigma' if kind == 'gaussian' else 'trail length', 'angle', 'beta']
            bounds = [names[i]+(' lower' if value < 0 else ' upper')
                      for i, value in enumerate(fitted.active_mask) if value]
            status = 'parameter bound: '+', '.join(bounds)
        elif not full_rank:
            status = 'unidentifiable parameters'
        else:
            status = 'converged'
        flux_snr = None
        beta_error = None
        if status == 'converged':
            covariance_parameters = (vectors_parameters.T / singular**2) @ vectors_parameters
            flux_error = np.sqrt(max(float(covariance_parameters[3, 3]), 0)) / scales[3]
            if np.isfinite(flux_error) and flux_error > 0:
                flux_snr = float(parameters[3] / flux_error)
            if kind == 'moffat':
                beta_error = float(np.sqrt(max(covariance_parameters[9, 9], 0))/scales[9])
        reduced = chi2 / (data.size-len(parameters))
        # Four-sigma support, including fitted center and half a detector pixel.
        support = (parameters[7]/2 + 4*parameters[6] if kind != 'gaussian'
                   else 4*max(parameters[6:8])) + max(abs(parameters[4:6])) + .5
        fraction = None
        if kind == 'moffat':
            unit = parameters.copy()
            unit[:4] = [0, 0, 0, 1]
            fraction = float(evaluate(unit).sum())
        if status != 'converged':
            quality = 'not assessed'
        elif (fraction is not None and fraction < .99) or (fraction is None and support > radius):
            quality = 'profile truncated'
        elif flux_snr is None or flux_snr < 20:
            quality = 'low integrated significance'
        elif reduced > 2 or np.max(np.abs(fitted.fun)) > 8:
            quality = 'residual mismatch'
        else:
            quality = 'passes descriptive checks'
        rendered = evaluate(parameters)
        science = data.copy()
        difference = science-rendered
        for array in (science, rendered, difference):
            array.setflags(write=False)
        core_width, fitted_extent = float(parameters[6]), float(parameters[7])
        fitted_angle = float(np.degrees(parameters[8]) % 180)
        if kind == 'gaussian' and fitted_extent < core_width:
            core_width, fitted_extent = fitted_extent, core_width
            fitted_angle = (fitted_angle+90) % 180
        profile = fitted_profile_t(status, quality, reduced, flux_snr,
                                   core_width, fitted_extent, fitted_angle,
                                   profile_preview_t(science, rendered, difference),
                                   float(parameters[9]) if kind == 'moffat' else None, beta_error, fraction,
                                   tuple(float(value) for value in parameters))
        results.append((status == 'converged', chi2, profile, parameters.copy()))
    valid = [result for result in results if result[0]]
    best = min(valid or results, key=lambda result: result[1])
    return best[2], best[3]
