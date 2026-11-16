# Copyright (c) 2026 Sattarov T.N.
# Licensed under the MIT License
import numpy as np
from threei.processing.dtypes import as_scientific_float_array
from threei.processing.denoise_wavelets import config_t as wavelet_config_t, compute as compute_wavelets
from skimage.restoration import (
    denoise_nl_means,
    denoise_tv_chambolle,
    estimate_sigma,
)


def normalize_denoise_method (method):
    normalized = str (method or "nlm").strip ().lower ().replace (" ", "")
    aliases = {
        "nlm": "nlm",
        "starlet": "starlet",
        "bayes": "bayes",
        "bayesshrink": "bayes",
        "tv": "tv",
        "nlm+tv": "nlm+tv",
        "nlm_tv": "nlm+tv",
        "nlmtv": "nlm+tv",
        "tv+nlm": "tv+nlm",
        "tv_nlm": "tv+nlm",
        "tvnlm": "tv+nlm",
    }
    if normalized not in aliases:
        raise ValueError ('method: "nlm", "tv", "nlm+tv", "tv+nlm", "starlet", "bayes"')
    return aliases [normalized]


def preview_denoise_method (method):
    normalized = normalize_denoise_method (method)
    return normalized


def _odd_positive_int (value):
    size = max (1, int (value))
    if size % 2 == 0:
        size += 1
    return size


def _positive_int (value):
    return max (1, int (value))


def _sky_sample (image, sky_mask):
    if sky_mask is None:
        return image

    mask = np.asarray (sky_mask, dtype = bool)
    if mask.shape != image.shape or not np.any (mask):
        return image
    return image [mask]


def _mad_sigma (sample):
    finite = np.asarray (sample) [np.isfinite (sample)]
    if finite.size < 2:
        return 0.0

    median = float (np.median (finite))
    mad = float (np.median (np.abs (finite - median)))
    sigma = 1.4826 * mad
    if not np.isfinite (sigma) or sigma <= 0.0:
        return 0.0
    return sigma


def estimate_denoise_noise_sigma (image, sky_mask = None):
    image = as_scientific_float_array(image)
    if image.ndim != 2 or image.size == 0 or not np.isfinite(image).all():
        raise ValueError("Denoise noise estimation requires a non-empty finite 2D image")
    sample = _sky_sample (image, sky_mask)

    sigma = np.nan
    if sample.ndim == image.ndim:
        try:
            sigma = float (np.median (estimate_sigma (sample, channel_axis = None)))
        except Exception:
            sigma = np.nan

    if not np.isfinite (sigma) or sigma <= 0.0:
        sigma = _mad_sigma (sample)
    return sigma


def denoise_structures (
    image,
    method = "nlm",
    sky_mask = None,
    nlm_h_factor = 0.7,
    tv_weight = 0.02,
    patch_size = 5,
    patch_distance = 6,
    *,
    noise_sigma = None,
    tv_weight_units = "absolute",
    wavelet_config: wavelet_config_t | None = None,
):
    img = as_scientific_float_array (image)
    if img.ndim != 2 or img.size == 0:
        raise ValueError("Denoise requires a non-empty 2D image")
    if not np.all(np.isfinite(img)):
        raise ValueError("Denoise requires finite pixels; NaN/Inf masks are not supported")
    if normalize_denoise_method(method) in ("starlet", "bayes"):
        return compute_wavelets(img, normalize_denoise_method(method), wavelet_config or wavelet_config_t(), noise_sigma).image
    if tv_weight_units not in ("absolute", "noise_sigma"):
        raise ValueError("TV weight units must be absolute or noise_sigma")
    if not np.isfinite(tv_weight) or tv_weight < 0:
        raise ValueError("TV weight must be finite and non-negative")
    if not np.isfinite(nlm_h_factor) or nlm_h_factor < 0:
        raise ValueError("NLM strength must be finite and non-negative")
    resolved_sigma = noise_sigma
    if resolved_sigma is not None and (not np.isfinite(resolved_sigma) or resolved_sigma < 0):
        raise ValueError("Noise sigma must be finite and non-negative")
    if tv_weight_units == "noise_sigma" and resolved_sigma is None:
        resolved_sigma = estimate_denoise_noise_sigma(img, sky_mask)
    resolved_tv_weight = tv_weight * resolved_sigma if tv_weight_units == "noise_sigma" else tv_weight
    safe_patch_size = _odd_positive_int (patch_size)
    safe_patch_distance = _positive_int (patch_distance)

    def nlm (x):
        sigma = estimate_denoise_noise_sigma(x, sky_mask) if resolved_sigma is None else resolved_sigma
        if sigma <= 0.0 or nlm_h_factor == 0.0:
            return x.copy ()
        h = nlm_h_factor * sigma
        return denoise_nl_means (
            x,
            h = h,
            sigma = sigma,
            fast_mode = True,
            patch_size = safe_patch_size,
            patch_distance = safe_patch_distance,
            channel_axis = None,
            preserve_range = True,
        )

    def tv (x):
        if resolved_tv_weight == 0.0:
            return x.copy()
        return denoise_tv_chambolle (x, weight = resolved_tv_weight, channel_axis = None)

    m = normalize_denoise_method (method)

    if m == "nlm":
        return nlm (img)
    if m == "tv":
        return tv (img)
    if m == "nlm+tv":
        return tv (nlm (img))
    if m == "tv+nlm":
        return nlm (tv (img))

    raise ValueError ('method: "nlm", "tv", "nlm+tv", "tv+nlm", "starlet", "bayes"')
