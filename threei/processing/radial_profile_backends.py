# Copyright (c) 2026 Sattarov T.N.
# Licensed under the MIT License
from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from threei.processing.radial_profile_numba import (
    numba_available,
    numba_unavailable_reason,
)

radial_profile_backend_t = Literal["reference_median", "numba_median_exact", "numba_mean_fast"]


@dataclass(slots=True, frozen=True)
class radial_profile_backend_resolution_t:
    requested: radial_profile_backend_t
    used: radial_profile_backend_t
    fallback_reason: str | None = None


def normalized_radial_profile_backend(value: object) -> radial_profile_backend_t:
    normalized = str(value or "reference_median").strip().lower()
    if normalized in {"numba_median", "median_fast", "exact_median", "numba_median_exact"}:
        return "numba_median_exact"
    if normalized in {"numba", "numba_fast", "mean_fast", "numba_mean_fast"}:
        return "numba_mean_fast"
    return "reference_median"


def resolve_radial_profile_backend(
    value: object,
) -> radial_profile_backend_resolution_t:
    requested = normalized_radial_profile_backend(value)
    if requested in {"numba_median_exact", "numba_mean_fast"}:
        if numba_available():
            return radial_profile_backend_resolution_t(requested, requested)
        return radial_profile_backend_resolution_t(
            requested,
            "reference_median",
            numba_unavailable_reason(),
        )
    return radial_profile_backend_resolution_t(requested, "reference_median")


def default_radial_profile_backend_for_ui() -> radial_profile_backend_t:
    if numba_available():
        return "numba_median_exact"
    return "reference_median"


def radial_profile_backend_choices() -> tuple[tuple[str, radial_profile_backend_t], ...]:
    choices: list[tuple[str, radial_profile_backend_t]] = []
    if numba_available():
        choices.append(("Numba median exact", "numba_median_exact"))
        choices.append(("Numba mean fast", "numba_mean_fast"))
    choices.append(("Reference median", "reference_median"))
    return tuple(choices)


def radial_profile_backend_statistic(backend: object) -> str:
    resolution = resolve_radial_profile_backend(backend)
    if resolution.used == "numba_mean_fast":
        return "mean"
    return "median"


__all__ = [
    "default_radial_profile_backend_for_ui",
    "normalized_radial_profile_backend",
    "numba_available",
    "numba_unavailable_reason",
    "radial_profile_backend_choices",
    "radial_profile_backend_resolution_t",
    "radial_profile_backend_statistic",
    "radial_profile_backend_t",
    "resolve_radial_profile_backend",
]
