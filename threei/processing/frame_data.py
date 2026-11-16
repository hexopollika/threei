# Copyright (c) 2026 Sattarov T.N.
# Licensed under the MIT License
"""Instrument-independent inputs for scientific frame preparation.

Readers own header interpretation. These values describe the arrays supplied,
not necessarily the original detector samples. Missing information stays None.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

import numpy as np
from astropy.wcs import WCS


signal_unit_t = Literal["adu", "electron", "adu/s", "electron/s", "unknown"]


@dataclass(frozen=True, slots=True)
class parameter_origin_t:
    kind: Literal["header", "estimated", "manual", "derived"]
    description: str


@dataclass(frozen=True, slots=True)
class exposure_t:
    seconds: float
    origin: parameter_origin_t


@dataclass(frozen=True, slots=True)
class calibration_step_t:
    name: str
    status: Literal["applied", "not_applied", "unknown"]
    origin: parameter_origin_t


@dataclass(frozen=True, slots=True)
class sampled_psf_t:
    """Intensity kernel centred on its middle pixel, sampled on the input grid.

    It must describe the target's effective PSF, including relevant tracking.
    A stellar profile or a seeing category alone does not meet this contract.
    """

    kernel: np.ndarray
    origin: parameter_origin_t
    assessment: str


@dataclass(frozen=True, slots=True)
class signal_transform_t:
    operation: str
    scale: float
    input_unit: signal_unit_t
    input_unit_origin: parameter_origin_t | None
    exposure: exposure_t


@dataclass(frozen=True, slots=True)
class frame_metadata_t:
    signal_unit: signal_unit_t = "unknown"
    unit_origin: parameter_origin_t | None = None
    exposure: exposure_t | None = None
    calibration: tuple[calibration_step_t, ...] = ()
    # An absent step means unknown, not successfully calibrated.
    transformations: tuple[signal_transform_t, ...] = ()
    raw_signal_unit: str | None = None
    raw_signal_unit_origin: parameter_origin_t | None = None
    preparation_notes: tuple[str, ...] = ()
    band_id: str | None = None
    band_origin: parameter_origin_t | None = None


@dataclass(frozen=True, slots=True)
class frame_input_t:
    science: np.ndarray
    metadata: frame_metadata_t = field(default_factory=frame_metadata_t)
    wcs: WCS | None = None
    uncertainty: np.ndarray | None = None
    uncertainty_kind: Literal["stddev", "variance"] = "stddev"
    dq: np.ndarray | None = None
    exclusion_mask: np.ndarray | None = None
    psf: sampled_psf_t | None = None


@dataclass(frozen=True, slots=True)
class preparation_policy_t:
    output: Literal["native", "rate"] = "native"
    # None excludes every nonzero DQ value; zero explicitly ignores DQ bits.
    bad_bits: int | None = None


@dataclass(frozen=True, slots=True)
class prepared_frame_t:
    science: np.ndarray
    variance: np.ndarray | None
    valid_mask: np.ndarray
    metadata: frame_metadata_t
    wcs: WCS | None
    psf: sampled_psf_t | None
