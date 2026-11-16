"""Informational nested-window stability and predictive context residuals.

Nominal thresholds assume the supplied diagonal noise model. They do not
change descriptive fit acceptance and are not target-PSF readiness tests.
"""

import numpy as np
from scipy.stats import norm

from threei.operation import checkpoint
from threei.processing.psf_models import (
    fitted_profile_t,
    stability_t,
    surroundings_t,
    assessment_t,
)
from threei.processing.stellar_fitting import evaluator_t, fit
from threei.processing.stellar_windows import context_t

STABILITY_LIMIT = 13.276704135987622
BACKGROUND_ALPHA = 0.01


def crop(a: np.ndarray, r: int) -> np.ndarray:
    c = (a.shape[0] - 1) // 2
    return a[c - r : c + r + 1, c - r : c + r + 1]


def _evaluator(r: int) -> evaluator_t:
    yy, xx = np.indices((2 * r + 1, 2 * r + 1), dtype=float) - r
    return evaluator_t(np.array([xx, yy]), "moffat")


def _model(p: np.ndarray, r: int) -> np.ndarray:
    return _evaluator(r)(p)


def jacobian(p: np.ndarray, r: int, var: np.ndarray) -> np.ndarray:
    # Central differences; parameter scale protects small sky slopes.
    evaluate = _evaluator(r)
    noise = np.sqrt(var)
    columns = []
    for i in range(10):
        checkpoint()
        step = 1e-5 * max(abs(p[i]), 1.0)
        plus, minus = p.copy(), p.copy()
        plus[i] += step
        minus[i] -= step
        columns.append(
            ((evaluate(plus) - evaluate(minus)) / (2 * step) / noise).ravel()
        )
    return np.column_stack(columns)


def influence(j: np.ndarray) -> np.ndarray:
    scales = np.linalg.norm(j, axis=0)
    if not np.all(np.isfinite(scales)) or np.any(scales <= 0):
        raise ValueError("unidentifiable linearization")
    u, s, v = np.linalg.svd(j / scales, full_matrices=False)
    if s[-1] <= 1e-8 * s[0]:
        raise ValueError("unidentifiable linearization")
    return ((v.T / s) @ u.T) / scales[:, None]


def features(p: np.ndarray) -> np.ndarray:
    gamma = p[6] * np.sqrt(2 * p[9])
    return np.array(
        [np.log(2 * gamma * np.sqrt(2 ** (1 / p[9]) - 1)), np.log(p[9]), p[7], p[8]]
    )


def feature_jacobian(p: np.ndarray) -> np.ndarray:
    j = []
    for i in range(10):
        checkpoint()
        h = 1e-5 * max(abs(p[i]), 1.0)
        a, b = p.copy(), p.copy()
        a[i] += h
        b[i] -= h
        j.append((features(a) - features(b)) / (2 * h))
    return np.array(j).T


def _stability(
    context: context_t,
    radius: int,
    parameters: np.ndarray,
    primary_influence: np.ndarray,
) -> stability_t:
    if radius == 20:
        return stability_t("not assessed", "No second admissible window")
    data, variance = crop(context.science, 20), crop(context.variance, 20)
    trail, seed = fit(data, variance, "trail", radius=20)
    verification, small_parameters = fit(
        data,
        variance,
        "moffat",
        seed if trail.numerical_status == "converged" else None,
        radius=20,
    )
    residual = verification.preview.residual
    if (
        verification.numerical_status != "converged"
        or verification.flux_snr is None
        or verification.flux_snr < 20
        or verification.reduced_chi2 > 2
        or residual is None
        or np.max(abs(residual) / np.sqrt(variance)) > 8
    ):
        return stability_t("not assessed", "Verification 41 fit unreliable")
    small_influence = influence(jacobian(small_parameters, 20, variance))
    small = feature_jacobian(small_parameters) @ small_influence
    embedded = np.zeros((4, 2 * radius + 1, 2 * radius + 1))
    embedded[:, radius - 20 : radius + 21, radius - 20 : radius + 21] = small.reshape(
        4, 41, 41
    )
    difference = feature_jacobian(parameters) @ primary_influence - embedded.reshape(
        4, -1
    )
    covariance = difference @ difference.T
    delta = features(parameters) - features(small_parameters)
    delta[3] = (delta[3] + np.pi / 2) % np.pi - np.pi / 2
    scale = np.sqrt(np.diag(covariance))
    if not np.all(np.isfinite(scale)) or np.any(scale <= 0):
        raise ValueError("stability covariance singular")
    correlation = covariance / np.outer(scale, scale)
    eigenvalues = np.linalg.eigvalsh(correlation)
    if eigenvalues[0] <= eigenvalues[-1] * 1e-10:
        raise ValueError("stability covariance singular")
    standardized = delta / scale
    statistic = float(standardized @ np.linalg.solve(correlation, standardized))
    return stability_t(
        "changed" if statistic > STABILITY_LIMIT else "consistent",
        "Compared with 41px; shared-pixel covariance, nominal 99% threshold",
        statistic,
    )


def _surroundings(
    context: context_t,
    radius: int,
    parameters: np.ndarray,
    primary_influence: np.ndarray,
) -> surroundings_t:
    data, variance, valid = context.science, context.variance, context.valid
    safe_variance = np.where(valid, variance, 1.0)
    full_jacobian = jacobian(parameters, 48, safe_variance)
    covariance = primary_influence @ primary_influence.T
    z = np.where(
        valid, (data - _model(parameters, 48)) / np.sqrt(safe_variance), 0.0
    ).ravel()
    yy, xx = np.indices(data.shape) - 48
    inside = np.maximum(abs(xx), abs(yy)) <= radius
    prediction_variance = 1 + np.einsum(
        "ij,jk,ik->i", full_jacobian, covariance, full_jacobian
    )
    prediction_variance[inside.ravel()] -= 2 * np.sum(
        full_jacobian[inside.ravel()] * primary_influence.T, axis=1
    )
    if not np.all(np.isfinite(prediction_variance[valid.ravel()])) or np.any(
        prediction_variance[valid.ravel()] <= 0
    ):
        raise ValueError("invalid predictive variance")
    normalized = np.zeros(data.size)
    normalized[valid.ravel()] = z[valid.ravel()] / np.sqrt(
        prediction_variance[valid.ravel()]
    )
    peak = float(np.max(abs(normalized[valid.ravel()])))
    tile_scores = []
    background_valid = valid & (np.maximum(abs(xx), abs(yy)) > 16)
    for y in range(0, 90, 8):
        checkpoint()
        for x in range(0, 90, 8):
            mask = np.zeros(data.shape, dtype=bool)
            mask[y : y + 8, x : x + 8] = background_valid[y : y + 8, x : x + 8]
            count = int(mask.sum())
            if count < 48:
                continue
            weights = mask.ravel().astype(float) / np.sqrt(count)
            mean_jacobian = weights @ full_jacobian
            sigma2 = (
                1
                + float(mean_jacobian @ covariance @ mean_jacobian)
                - 2 * float(mean_jacobian @ primary_influence @ weights[inside.ravel()])
            )
            if not np.isfinite(sigma2) or sigma2 <= 0:
                raise ValueError("invalid tile variance")
            tile_scores.append(float(weights @ z / np.sqrt(sigma2)))
    threshold = (
        float(norm.isf(BACKGROUND_ALPHA / (2 * len(tile_scores))))
        if tile_scores
        else None
    )
    maximum = max(map(abs, tile_scores), default=None)
    science = np.where(valid, data, 0.0)
    residual = normalized.reshape(data.shape)
    valid = valid.copy()
    for array in (science, valid, residual):
        array.setflags(write=False)
    return surroundings_t(
        bool(np.all(valid[~inside])),
        float(valid.mean()),
        peak,
        len(tile_scores),
        maximum,
        threshold,
        peak > 8,
        maximum is not None and threshold is not None and maximum > threshold,
        science,
        valid,
        residual,
    )


def assess(
    context: context_t, radius: int, primary: fitted_profile_t, parameters: np.ndarray
) -> assessment_t:
    """Assessment failures remain separate from the primary fit and each other."""
    unavailable = stability_t("not assessed", "Numerical fit unavailable")
    if primary.numerical_status != "converged":
        return assessment_t(
            unavailable, surroundings_reason="Numerical fit unavailable"
        )
    try:
        primary_influence = influence(
            jacobian(parameters, radius, crop(context.variance, radius))
        )
    except (ValueError, FloatingPointError, np.linalg.LinAlgError) as exc:
        reason = str(exc)
        return assessment_t(
            stability_t("not assessed", reason), surroundings_reason=reason
        )
    try:
        stability = _stability(context, radius, parameters, primary_influence)
    except (ValueError, FloatingPointError, np.linalg.LinAlgError) as exc:
        stability = stability_t("not assessed", str(exc))
    try:
        surroundings = _surroundings(context, radius, parameters, primary_influence)
    except (ValueError, FloatingPointError, np.linalg.LinAlgError) as exc:
        return assessment_t(stability, surroundings_reason=str(exc))
    return assessment_t(
        stability, surroundings, "97px context; conditional diagonal-noise prediction"
    )
