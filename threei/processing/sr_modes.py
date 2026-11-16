"""Reconstruction modes and conservative single-band eligibility."""
from __future__ import annotations

from collections.abc import Sequence
from threei.processing.frame_data import frame_metadata_t


AVAILABLE_MODES = ("classic", "single_band", "single_band_psf", "multi_band")


def validate_mode(mode: str) -> None:
    if mode not in AVAILABLE_MODES:
        raise ValueError(f"MFSR mode is unavailable: {mode}")


def validate_bands(
    mode: str, metadata: Sequence[frame_metadata_t | None], unknown_band: str = "",
) -> None:
    validate_mode(mode)
    if mode == "classic":
        return
    bands = set()
    for index, item in enumerate(metadata):
        band = item.band_id if item is not None else None
        band = band or unknown_band.strip()
        if not band:
            raise ValueError(f"{mode}: frame {index + 1} has an unknown filter; assign Unknown band explicitly")
        bands.add(band)
    if mode == "multi_band":
        if len(bands) < 2:
            raise ValueError("Multi-band requires at least two confirmed filters")
        return
    if len(bands) > 1:
        raise ValueError("Single-band requires one filter. Found: " + "; ".join(sorted(bands)))
