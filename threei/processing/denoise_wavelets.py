"""Experimental wavelet denoising in unscaled scientific image units."""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pywt
from scipy.ndimage import convolve1d
from skimage.restoration import denoise_wavelet, estimate_sigma

from threei.operation import checkpoint
from threei.processing.dtypes import as_scientific_float_array


@dataclass(frozen=True, slots=True)
class config_t:
    levels: int = 3
    threshold: float = 3.0
    scale_factors: tuple[float, ...] = (1., 1., 1., 1., 1., 1.)
    bayes_strength: float = 1.
    background: tuple[tuple[int, int, int, int], ...] = ()
    diagnostics: bool = False


@dataclass(frozen=True, slots=True)
class result_t:
    image: np.ndarray
    scale_sigmas: tuple[float, ...] = ()
    details: tuple[np.ndarray, ...] = ()
    coarse: np.ndarray | None = None


def scientific_image(image) -> np.ndarray:
    source = as_scientific_float_array(image)
    if source.ndim != 2 or source.size == 0 or not np.isfinite(source).all():
        raise ValueError("Wavelet denoise requires a non-empty finite 2D image")
    return source


def background_mask(shape, regions):
    mask = np.zeros(shape, dtype=bool)
    for y0, y1, x0, x1 in regions:
        if not (0 <= y0 < y1 <= shape[0] and 0 <= x0 < x1 <= shape[1]):
            raise ValueError("Background bounds must lie within the source image")
        mask[y0:y1, x0:x1] = True
    if regions and not mask.any():
        raise ValueError("Background selection is empty")
    return mask


def background_sigma(image, regions) -> float:
    source = scientific_image(image)
    background_mask(source.shape, regions)
    estimates = []
    for y0, y1, x0, x1 in regions:
        sample = source[y0:y1, x0:x1]
        if min(sample.shape) < 8:
            raise ValueError("Background rectangles must be at least 8 x 8 pixels")
        estimate = float(estimate_sigma(sample, channel_axis=None))
        if not np.isfinite(estimate) or estimate < 0:
            raise ValueError("Background noise could not be estimated")
        estimates.append(estimate)
    if not estimates:
        raise ValueError("Select at least one background rectangle")
    return float(np.median(estimates))


def max_starlet_levels(shape) -> int:
    return max(0, int(np.floor(np.log2((min(shape) - 1) / 4 + 1))))


def decompose(image, levels):
    source = scientific_image(image)
    if not 1 <= levels <= min(6, max_starlet_levels(source.shape)):
        raise ValueError(f"Starlet levels must be between 1 and {min(6, max_starlet_levels(source.shape))} for this image")
    coarse = source
    details = []
    for index in range(levels):
        checkpoint("Starlet decomposition", index, levels)
        spacing = 2**index
        kernel = np.zeros(4 * spacing + 1)
        kernel[::spacing] = np.array([1, 4, 6, 4, 1]) / 16
        smoothed = convolve1d(convolve1d(coarse, kernel, axis=0, mode="reflect"),
                             kernel, axis=1, mode="reflect")
        details.append(coarse - smoothed)
        coarse = smoothed
    return tuple(details), coarse


def white_noise_gains(levels):
    previous = np.ones(1)
    gains = []
    for index in range(levels):
        kernel = np.zeros(4 * 2**index + 1)
        kernel[::2**index] = np.array([1, 4, 6, 4, 1]) / 16
        current = np.convolve(previous, kernel)
        padded = np.pad(previous, ((current.size - previous.size)//2,))
        variance = np.dot(previous, previous)**2 + np.dot(current, current)**2 - 2*np.dot(padded, current)**2
        gains.append(float(np.sqrt(max(0., variance))))
        previous = current
    return tuple(gains)


def scale_sample(detail, regions, margin):
    shape = detail.shape
    mask = np.zeros(shape, dtype=bool)
    # Only interiors of each selected rectangle are used: wavelet support must
    # remain inside the background, rather than importing nearby source signal.
    for y0, y1, x0, x1 in regions or ((0, shape[0], 0, shape[1]),):
        y0, y1, x0, x1 = y0 + margin, y1 - margin, x0 + margin, x1 - margin
        if y0 < y1 and x0 < x1:
            mask[y0:y1, x0:x1] = True
    sample = detail[mask]
    if sample.size < 16:
        raise ValueError("Background interiors are too small for the requested Starlet scales")
    return sample


def compute(image, method: str, config: config_t, noise_sigma: float | None = None) -> result_t:
    source = scientific_image(image)
    background_mask(source.shape, config.background)
    if noise_sigma is not None and (not np.isfinite(noise_sigma) or noise_sigma < 0):
        raise ValueError("Noise sigma must be finite and non-negative")
    if config.levels < 1 or config.levels > 6:
        raise ValueError("Wavelet levels must be between 1 and 6")
    if method == "bayes":
        maximum = pywt.dwtn_max_level(source.shape, "db2")
        if config.levels > maximum:
            raise ValueError(f"BayesShrink supports at most {maximum} levels for this image")
        if not np.isfinite(config.bayes_strength) or config.bayes_strength < 0:
            raise ValueError("BayesShrink noise multiplier must be finite and non-negative")
        if np.ptp(source) == 0:
            return result_t(source.copy())
        sigma = noise_sigma
        if sigma is None:
            sigma = background_sigma(source, config.background) if config.background else float(estimate_sigma(source, channel_axis=None))
        if not np.isfinite(sigma) or sigma < 0:
            raise ValueError("BayesShrink noise could not be estimated")
        if sigma == 0 or config.bayes_strength == 0:
            return result_t(source.copy())
        checkpoint("BayesShrink denoise")
        output = denoise_wavelet(source, sigma=sigma * config.bayes_strength,
            wavelet="db2", mode="soft", wavelet_levels=config.levels,
            method="BayesShrink", rescale_sigma=False, channel_axis=None)
        return result_t(np.asarray(output, dtype=source.dtype))
    if method != "starlet":
        raise ValueError("Wavelet method must be starlet or bayes")
    if not np.isfinite(config.threshold) or config.threshold < 0:
        raise ValueError("Starlet threshold must be finite and non-negative")
    factors = config.scale_factors[:config.levels]
    if len(factors) != config.levels or any(not np.isfinite(v) or v < 0 for v in factors):
        raise ValueError("Supply one non-negative finite factor per Starlet scale")
    details, coarse = decompose(source, config.levels)
    if noise_sigma is not None:
        sigmas = tuple(noise_sigma * gain for gain in white_noise_gains(config.levels))
    else:
        sigmas = []
        for index, detail in enumerate(details):
            sample = scale_sample(detail, config.background, 2*(2**(index+1)-1))
            sigmas.append(float(np.median(np.abs(sample - np.median(sample))) / .6744897501960817))
        sigmas = tuple(sigmas)
    output = coarse.copy()
    for index, (detail, sigma, factor) in enumerate(zip(details, sigmas, factors)):
        checkpoint("Starlet thresholding", index, config.levels)
        threshold = config.threshold * factor * sigma
        output += np.sign(detail) * np.maximum(np.abs(detail) - threshold, 0)
    if config.threshold == 0 or not any(factors) or noise_sigma == 0:
        output = source.copy()
    return result_t(output, sigmas, details if config.diagnostics else (), coarse if config.diagnostics else None)
