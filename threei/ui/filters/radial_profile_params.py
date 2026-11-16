# Copyright (c) 2026 Sattarov T.N.
# Licensed under the MIT License
from __future__ import annotations

from dataclasses import dataclass

from threei.processing.radial_profile import (
    DEFAULT_RADIAL_PROFILE_DIVISION_EPS,
    normalized_radial_profile_ellipse_mask,
    normalized_radial_profile_output_mode,
    normalized_radial_profile_radius_mode,
    normalized_radial_profile_division_eps,
    radial_profile_ellipse_mask_t,
)
from threei.processing.radial_profile_backends import (
    default_radial_profile_backend_for_ui,
    resolve_radial_profile_backend,
)


DEFAULT_DIVISION_EPS = DEFAULT_RADIAL_PROFILE_DIVISION_EPS
RADIUS_MODE_CHOICES = (
    ("Off", "none"),
    ("Profile only", "profile"),
    ("Result only", "result"),
    ("Profile + result", "profile_and_result"),
)


@dataclass(slots=True, frozen=True)
class _radial_profile_request_params_t:
    backend: str
    bin_width_px: float
    profile_smoothing_sigma_px: float
    clip: float
    target_center_yx: tuple[float, float]
    output_mode: str = "radial_residual"
    division_eps: float = DEFAULT_DIVISION_EPS
    radius_mode: str = "none"
    processing_radius_px: float | None = None
    profile_masks: tuple[radial_profile_ellipse_mask_t, ...] = ()
    algorithm_version: int = 2

    @classmethod
    def from_request(cls, request) -> "_radial_profile_request_params_t":
        raw_center = request["target_center_yx"]
        raw_radius = request.get("processing_radius_px", None)
        return cls(
            algorithm_version=int(request.get("algorithm_version", 2)),
            backend=str(request.get("backend", default_radial_profile_backend_for_ui())),
            bin_width_px=float(request["bin_width_px"]),
            profile_smoothing_sigma_px=float(request["profile_smoothing_sigma_px"]),
            clip=float(request["clip"]),
            target_center_yx=(float(raw_center[0]), float(raw_center[1])),
            output_mode=normalized_radial_profile_output_mode(
                request.get("output_mode", "radial_residual")
            ),
            division_eps=normalized_radial_profile_division_eps(
                request.get("division_eps", DEFAULT_DIVISION_EPS)
            ),
            radius_mode=normalized_radial_profile_radius_mode(
                request.get("radius_mode", "none")
            ),
            processing_radius_px=(
                float(raw_radius) if raw_radius is not None else None
            ),
            profile_masks=_profile_masks_from_request(request),
        )

    def to_payload(self) -> dict:
        return {
            "algorithm_version": self.algorithm_version,
            "backend": str(resolve_radial_profile_backend(self.backend).requested),
            "bin_width_px": float(self.bin_width_px),
            "profile_smoothing_sigma_px": float(self.profile_smoothing_sigma_px),
            "clip": float(self.clip),
            "target_center_yx": tuple(self.target_center_yx),
            "output_mode": normalized_radial_profile_output_mode(self.output_mode),
            "division_eps": normalized_radial_profile_division_eps(self.division_eps),
            "radius_mode": str(self.radius_mode),
            "processing_radius_px": (
                float(self.processing_radius_px)
                if self.processing_radius_px is not None
                else None
            ),
            "profile_masks": tuple(_mask_payload(mask) for mask in self.profile_masks),
        }

def _profile_masks_from_request(request) -> tuple[radial_profile_ellipse_mask_t, ...]:
    raw_masks = request.get("profile_masks", ())
    masks = []
    try:
        raw_mask_items = tuple(raw_masks or ())
    except Exception:
        raw_mask_items = ()
    for raw_mask in raw_mask_items:
        mask = _mask_from_payload(raw_mask)
        if mask is not None:
            masks.append(mask)
    return tuple(masks)


def _mask_from_payload(payload) -> radial_profile_ellipse_mask_t | None:
    if isinstance(payload, radial_profile_ellipse_mask_t):
        return normalized_radial_profile_ellipse_mask(payload)
    if not isinstance(payload, dict):
        return None
    if not bool(payload.get("enabled", True)):
        return None
    if str(payload.get("shape", "ellipse")) != "ellipse":
        return None
    raw_center = payload.get("center_yx", (0.0, 0.0))
    raw_radius = payload.get("radius_yx", (0.0, 0.0))
    try:
        center_yx = (float(raw_center[0]), float(raw_center[1]))
        radius_yx = (float(raw_radius[0]), float(raw_radius[1]))
        angle_deg = float(payload.get("angle_deg", 0.0))
    except Exception:
        return None
    mask = radial_profile_ellipse_mask_t(
        enabled=True,
        center_yx=center_yx,
        radius_yx=radius_yx,
        angle_deg=angle_deg,
    )
    return normalized_radial_profile_ellipse_mask(mask)


def _mask_payload(mask: radial_profile_ellipse_mask_t) -> dict:
    return {
        "enabled": bool(mask.enabled),
        "shape": "ellipse",
        "center_yx": tuple(mask.center_yx),
        "radius_yx": tuple(mask.radius_yx),
        "angle_deg": float(mask.angle_deg),
    }


__all__ = [
    "DEFAULT_DIVISION_EPS",
    "RADIUS_MODE_CHOICES",
    "_radial_profile_request_params_t",
]
