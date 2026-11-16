"""MAGS v3: forward contribution maps with protected suppression.

Six full-source annular backgrounds expose model sensitivity. Multiple angles
check forward-model consistency, not independent evidence of physical reality.
All diagnostics and smoothing are full-source; ROI is only an output crop.
"""
from __future__ import annotations

from dataclasses import replace

import numpy as np
from scipy.ndimage import gaussian_filter, minimum_filter

from threei.processing.dtypes import as_scientific_float_array
from threei.processing.ls.classic import normalize_output_window_yx
from threei.processing.ls.mags_background import background_models, candidates, noise_sigma
from threei.processing.ls.mags_forward_models import analysis_config_t, diagnostic_t, presentation_config_t, result_t
from threei.processing.ls.models import mags_request_t
from threei.processing.ls.rotation_backend import rotate_window_into


def _rotate(image, request, angle, backend, order=None):
    result = np.empty_like(image)
    rotate_window_into(image, result, np.deg2rad(angle), request.center_yx,
                       (0, image.shape[0], 0, image.shape[1]),
                       request.order if order is None else order, backend=backend)
    return result


def _ghost(image, request, angle, backend):
    return -0.5 * (_rotate(image, request, angle, backend) + _rotate(image, request, -angle, backend))


def _rotation_supported(shape, center, angle, margin):
    yy, xx = np.indices(shape, dtype=np.float64)
    y, x = yy - center[0], xx - center[1]
    result = np.ones(shape, dtype=bool)
    for signed in (angle, -angle):
        t = np.deg2rad(signed)
        sy = center[0] + np.cos(t) * y + np.sin(t) * x
        sx = center[1] - np.sin(t) * y + np.cos(t) * x
        result &= (sy >= margin) & (sy < shape[0] - margin) & (sx >= margin) & (sx < shape[1] - margin)
    return result


def compute_forward_diagnostic(request: mags_request_t, config: analysis_config_t = analysis_config_t(),
                               rotation_backend: object = "scipy") -> diagnostic_t:
    image = as_scientific_float_array(request.image)
    if image.ndim != 2 or min(image.shape) < 2:
        raise ValueError("MAGS requires a two-dimensional image of at least 2 x 2 pixels")
    if not all(np.isfinite(v) for v in (*request.center_yx, request.angle_deg,
                                      config.angle_span_deg, config.threshold_sigma)):
        raise ValueError("MAGS center, angles and threshold must be finite")
    if config.threshold_sigma <= 0 or config.angle_span_deg < 0:
        raise ValueError("MAGS requires a positive threshold and non-negative angle span")
    finite = np.isfinite(image)
    if not finite.all():
        raise ValueError("LS MAGS requires finite pixels; NaN/Inf masks are not supported")
    clean = image
    noise = noise_sigma(image)
    dynamic_range = float(np.ptp(np.percentile(image[finite], (0.1, 99.9))))
    # Explicit numerical/dynamic floor prevents arbitrarily tiny floating tails
    # being called evidence in noiseless data. Recorded in result metadata.
    floor = max(dynamic_range * 0.005, float(np.finfo(image.dtype).eps) * max(1., float(np.max(np.abs(clean)))) * 8)
    threshold = max(noise, floor) * config.threshold_sigma
    classic = image + _ghost(image, request, request.angle_deg, rotation_backend)
    source_min = np.full_like(clean, np.inf)
    source_max = np.full_like(clean, -np.inf)
    ghost_min = source_min.copy()
    ghost_max = source_max.copy()
    first_codes = None
    agree = np.ones(clean.shape, dtype=bool)
    any_evidence = np.zeros(clean.shape, dtype=bool)
    selected_source = np.zeros_like(clean)
    selected_ghost = np.zeros_like(clean)
    selected_background = np.zeros_like(clean)
    for key, background in background_models(image, request.center_yx, noise):
        source = candidates(clean, background, threshold)
        ghost = _ghost(source, request, request.angle_deg, rotation_backend)
        codes = (np.abs(source) > threshold).astype(np.uint8) + 2 * (np.abs(ghost) > threshold).astype(np.uint8)
        if first_codes is None:
            first_codes = codes
        else:
            agree &= first_codes == codes
        any_evidence |= (np.abs(source) > threshold * 0.5) | (np.abs(ghost) > threshold * 0.5)
        np.minimum(source_min, source, out=source_min)
        np.maximum(source_max, source, out=source_max)
        np.minimum(ghost_min, ghost, out=ghost_min)
        np.maximum(ghost_max, ghost, out=ghost_max)
        if key == (1.0, 0.5):
            selected_source, selected_ghost, selected_background = source, ghost, background
    tolerance = max(threshold * 0.5, 2.0 * noise)
    unstable = ~agree | (source_max-source_min > tolerance) | (ghost_max-ghost_min > tolerance)
    angles = tuple(sorted({abs(float(request.angle_deg) + offset) for offset in
                           np.linspace(-config.angle_span_deg, config.angle_span_deg, 5)}))
    residual = clean - selected_background - selected_source
    error = np.zeros_like(clean)
    for angle in angles:
        mismatch = residual + _ghost(residual, request, angle, rotation_backend)
        np.maximum(error, np.abs(mismatch), out=error)
    uncertain = unstable | (error > max(threshold, 3.0 * noise))
    margin = threshold * 0.15 + 2.0 * noise
    uncertain |= (np.abs(np.abs(selected_source)-threshold) <= margin)
    uncertain |= (np.abs(np.abs(selected_ghost)-threshold) <= margin)
    # Interpolation boundaries and non-finite samples cannot authorize suppression.
    supported = _rotation_supported(clean.shape, request.center_yx, request.angle_deg, request.order + 1)
    # Include the interpolation footprint around missing samples.
    finite_support = minimum_filter(finite, size=2 * (request.order + 1) + 1).astype(image.dtype)
    valid_rotations = (_rotate(finite_support, request, request.angle_deg, rotation_backend, 1) > 0.999)
    valid_rotations &= (_rotate(finite_support, request, -request.angle_deg, rotation_backend, 1) > 0.999)
    unsafe = ~supported | ~finite | ~valid_rotations | ~np.isfinite(classic)
    uncertain |= unsafe
    codes = (np.abs(selected_source) > threshold).astype(np.uint8) + 2 * (np.abs(selected_ghost) > threshold).astype(np.uint8)
    # A polarity disagreement cannot be treated as a removable copy.
    uncertain |= (codes == 2) & (classic * selected_ghost <= 0)
    classes = np.zeros(clean.shape, dtype=np.uint8)
    classes[codes == 2] = 1
    classes[codes == 3] = 2
    classes[uncertain & (any_evidence | ~finite | ~valid_rotations)] = 3
    if abs(request.angle_deg) < 1e-10:
        classes.fill(0)
    metadata = {
        "pipeline_ls_mags_generation": "v3",
        "pipeline_ls_mags_model": "forward_candidates",
        "pipeline_ls_mags_nonfinite_policy": "reject_nonfinite",
        "pipeline_ls_mags_background": "annular_quantiles_25_50_75_widths_1_2",
        "pipeline_ls_mags_uncertainty": "heuristic_not_probability",
        "pipeline_ls_mags_threshold_sigma": float(config.threshold_sigma),
        "pipeline_ls_mags_threshold": float(threshold),
        "pipeline_ls_mags_noise_sigma": float(noise),
        "pipeline_ls_mags_noise_floor": float(floor),
        "pipeline_ls_mags_analysis_angles": angles,
        "pipeline_ls_mags_analysis_scope": "full_source",
        "pipeline_ls_mags_protected_classes": ("overlap", "uncertain"),
    }
    return diagnostic_t(classic, classes, selected_source, selected_ghost, threshold, metadata)


def present_diagnostic(diagnostic: diagnostic_t, config: presentation_config_t = presentation_config_t(),
                       output_window_yx=None) -> result_t:
    if config.mode not in {"highlight", "suppress"}:
        raise ValueError(f"Unsupported MAGS presentation: {config.mode!r}")
    if not np.isfinite(config.strength) or not 0 <= config.strength <= 1:
        raise ValueError("MAGS suppression strength must be between 0 and 1")
    eligible = diagnostic.classes == 1
    suppression = np.zeros_like(diagnostic.classic)
    if config.mode == "suppress":
        # Soften inward only. Mask AFTER smoothing: protected pixels remain exact.
        weight = gaussian_filter(eligible.astype(diagnostic.classic.dtype), 1.0, mode="constant")
        suppression[eligible] = weight[eligible] * config.strength
    image = diagnostic.classic.copy()
    image[eligible] *= 1.0 - suppression[eligible]
    metadata = {**diagnostic.metadata, "pipeline_ls_mags_output_mode": config.mode,
                "pipeline_ls_mags_suppression_strength": float(config.strength),
                "pipeline_ls_mags_correction_active": bool(config.mode == "suppress" and config.strength > 0),
                "pipeline_ls_mags_stage": config.mode}
    window = normalize_output_window_yx(output_window_yx, image.shape)
    if window is not None:
        y0, y1, x0, x1 = window
        region = np.s_[y0:y1, x0:x1]
        diagnostic = replace(diagnostic, classic=diagnostic.classic[region], classes=diagnostic.classes[region],
                             source=diagnostic.source[region], ghost=diagnostic.ghost[region])
        image, suppression = image[region].copy(), suppression[region].copy()
    return result_t(image, diagnostic, suppression, metadata)


def compute_forward_mags(request: mags_request_t, analysis: analysis_config_t = analysis_config_t(),
                         presentation: presentation_config_t = presentation_config_t(),
                         rotation_backend: object = "scipy") -> result_t:
    return present_diagnostic(compute_forward_diagnostic(request, analysis, rotation_backend),
                              presentation, request.output_window_yx)
