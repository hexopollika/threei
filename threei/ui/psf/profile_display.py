"""Model-aware presentation views; stored Gaussian fits and kernels are not mutated."""
from dataclasses import replace

import numpy as np

from threei.processing.psf_models import estimation_result_t, profile_shape_t, star_fit_t


def stars(estimation: estimation_result_t) -> tuple[star_fit_t, ...]:
    if estimation.diagnostic_model == 'gaussian':
        return estimation.stars
    result = []
    for star in estimation.stars:
        comparison = star.trail_diagnostics
        fitted = comparison.moffat if comparison is not None else None
        accepted = False
        reason = 'Moffat not calculated' if comparison is None else comparison.reason
        shape = None
        if fitted is not None:
            accepted = fitted.numerical_status == 'converged' and fitted.shape_status == 'passes descriptive checks'
            reason = fitted.shape_status if fitted.numerical_status == 'converged' else fitted.numerical_status
            if fitted.beta is not None:
                gamma = fitted.core_sigma_px*np.sqrt(2*fitted.beta)
                fwhm = float(2*gamma*np.sqrt(np.expm1(np.log(2)/fitted.beta)))
                shape = profile_shape_t(fwhm, fwhm, fitted.angle_deg)
        result.append(replace(star, accepted=accepted, reason=reason, covariance=None,
                              relative_rms=None, snr=fitted.flux_snr if fitted else None,
                              shape=shape, preview=fitted.preview if fitted else None, centroid_xy=None))
    return tuple(result)


def notes(estimation: estimation_result_t) -> tuple[str, ...]:
    """Scope individual-profile limitations separately from shared reconstruction."""
    return tuple('Individual Moffat + trail fits describe stellar profiles only; '
                 'target PSF is assessed separately by the common reconstruction.'
                 if text == 'Moffat target PSF unavailable: target motion and a shared local kernel are not established.'
                 else text for text in estimation.limitations)
