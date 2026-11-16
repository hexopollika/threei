# Copyright (c) 2026 Sattarov T.N.
# Licensed under the MIT License
"""Explicit, telescope-independent preparation; no implicit calibration or PSF fit."""
from __future__ import annotations

from dataclasses import replace

import numpy as np

from threei.operation import checkpoint
from threei.processing.frame_data import (
    frame_input_t,
    frame_metadata_t,
    parameter_origin_t,
    preparation_policy_t,
    prepared_frame_t,
    sampled_psf_t,
    signal_transform_t,
)


def _float_image(array: np.ndarray, shape: tuple[int, ...] | None = None) -> np.ndarray:
    if array.ndim != 2 or not array.size or array.dtype.kind not in "uif":
        raise ValueError("Expected a nonempty real numeric 2D image")
    if shape is not None and array.shape != shape:
        raise ValueError("Frame arrays must have the same shape")
    return np.array(array, dtype=np.float64, copy=True)


def _signal_scale(
    metadata: frame_metadata_t, policy: preparation_policy_t,
) -> tuple[float, frame_metadata_t]:
    if policy.output not in ("native", "rate"):
        raise ValueError("Unknown preparation output")
    if metadata.signal_unit not in ("adu", "electron", "adu/s", "electron/s", "unknown"):
        raise ValueError("Unsupported signal unit")
    exposure = metadata.exposure
    if exposure is not None and (not np.isfinite(exposure.seconds) or exposure.seconds <= 0):
        raise ValueError("Exposure must be finite and positive")
    if policy.output == "native" or metadata.signal_unit in ("adu/s", "electron/s"):
        return 1.0, metadata
    if metadata.signal_unit == "unknown" or exposure is None:
        raise ValueError("Rate conversion requires known count units and exposure")
    scale = 1.0 / exposure.seconds
    if not np.isfinite(scale) or not np.isfinite(scale * scale) or scale * scale == 0:
        raise ValueError("Exposure cannot be represented safely for rate conversion")
    origin = parameter_origin_t("derived", f"Divided by exposure {exposure.seconds!r} s")
    converted = replace(
        metadata,
        signal_unit="adu/s" if metadata.signal_unit == "adu" else "electron/s",
        unit_origin=origin,
        transformations=metadata.transformations + (signal_transform_t(
            operation="counts_to_rate", scale=scale, input_unit=metadata.signal_unit,
            input_unit_origin=metadata.unit_origin, exposure=exposure,
        ),),
    )
    return scale, converted


def _prepare_psf(psf: sampled_psf_t | None) -> sampled_psf_t | None:
    if psf is None:
        return None
    kernel = _float_image(psf.kernel)
    if any(size % 2 == 0 for size in kernel.shape):
        raise ValueError("PSF must have odd dimensions and a central pixel")
    if not np.isfinite(kernel).all() or np.any(kernel < 0):
        raise ValueError("PSF must be finite and nonnegative")
    total = float(kernel.sum())
    if not np.isfinite(total) or not np.isclose(total, 1.0, rtol=1e-6, atol=1e-12):
        raise ValueError("PSF must already be normalized to unit sum")
    kernel.setflags(write=False)
    return replace(psf, kernel=kernel)


def prepare_frame(
    frame: frame_input_t, policy: preparation_policy_t = preparation_policy_t(),
) -> prepared_frame_t:
    """Return independent read-only arrays, preserving unknown noise and PSF.

    Invalid science/uncertainty samples are excluded, never replaced by signal.
    ERR is standard deviation in science units; VAR is in squared science units.
    No gain, background, bias or flat correction is inferred here.
    """
    checkpoint("Preparing scientific frame…")
    if frame.wcs is not None and frame.wcs.pixel_n_dim != 2:
        raise ValueError("WCS must describe a two-dimensional input grid")
    scale, metadata = _signal_scale(frame.metadata, policy)
    science = _float_image(frame.science)
    with np.errstate(over="ignore", invalid="ignore"):
        science *= scale
    valid = np.isfinite(science)
    if frame.uncertainty_kind not in ("stddev", "variance"):
        raise ValueError("Unknown uncertainty representation")
    variance = None
    if frame.uncertainty is not None:
        variance = _float_image(frame.uncertainty, science.shape)
        valid &= np.isfinite(variance) & (variance > 0)
        with np.errstate(over="ignore", invalid="ignore", under="ignore"):
            if frame.uncertainty_kind == "stddev":
                variance *= scale
                variance **= 2
            else:
                variance *= scale * scale
        valid &= np.isfinite(variance) & (variance > 0)
        variance.setflags(write=False)
    checkpoint("Preparing scientific masks…")
    bits = policy.bad_bits
    if bits is not None and (not isinstance(bits, int) or isinstance(bits, bool) or bits < 0):
        raise ValueError("Bad DQ bits must be a nonnegative integer or None")
    if frame.dq is not None:
        dq = frame.dq
        if dq.shape != science.shape or dq.dtype.kind not in "uib":
            raise ValueError("DQ must be an integer or boolean image matching science")
        if np.any(dq < 0):
            raise ValueError("DQ values must be nonnegative")
        if bits is None:
            valid &= dq == 0
        else:
            if bits > np.iinfo(np.uint64).max:
                raise ValueError("Bad DQ bits exceed 64 bits")
            valid &= (dq.astype(np.uint64) & np.uint64(bits)) == 0
    if frame.exclusion_mask is not None:
        mask = frame.exclusion_mask
        if mask.shape != science.shape or mask.dtype.kind != "b":
            raise ValueError("Exclusion mask must be boolean and match science")
        valid &= ~mask
    psf = _prepare_psf(frame.psf)
    checkpoint("Finalizing scientific frame…")
    science.setflags(write=False)
    valid.setflags(write=False)
    return prepared_frame_t(
        science=science, variance=variance, valid_mask=valid, metadata=metadata,
        wcs=frame.wcs.deepcopy() if frame.wcs is not None else None, psf=psf,
    )
