# Copyright (c) 2026 Sattarov T.N.
# Licensed under the MIT License
from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

import numpy as np


image_mask_shape_t = Literal["ellipse"]
image_mask_origin_t = Literal["manual", "auto"]
MAX_IMAGE_MASK_NAME_LENGTH = 64


@dataclass(frozen=True, slots=True)
class image_mask_t:
    mask_id: str
    name: str
    enabled: bool
    shape: image_mask_shape_t
    center_yx: tuple[float, float]
    radius_yx: tuple[float, float]
    short_id: str = ""
    origin: image_mask_origin_t = "manual"
    angle_deg: float = 0.0

    def normalized(self) -> "image_mask_t | None":
        mask_id = str(self.mask_id or "").strip()
        if not mask_id:
            return None
        try:
            center_y = float(self.center_yx[0])
            center_x = float(self.center_yx[1])
            radius_y = float(self.radius_yx[0])
            radius_x = float(self.radius_yx[1])
        except Exception:
            return None
        values = (center_y, center_x, radius_y, radius_x)
        if not all(np.isfinite(value) for value in values):
            return None
        if radius_y <= 0.0 or radius_x <= 0.0:
            return None
        return image_mask_t(
            mask_id=mask_id,
            name=normalized_mask_name(self.name, fallback=mask_id),
            enabled=bool(self.enabled),
            shape="ellipse",
            center_yx=(center_y, center_x),
            radius_yx=(radius_y, radius_x),
            short_id=normalized_mask_short_id(self.short_id),
            origin=normalized_mask_origin(self.origin),
            angle_deg=normalized_mask_angle_deg(self.angle_deg),
        )

    def with_enabled(self, enabled: bool) -> "image_mask_t":
        return image_mask_t(
            mask_id=self.mask_id,
            name=self.name,
            enabled=bool(enabled),
            shape=self.shape,
            center_yx=self.center_yx,
            radius_yx=self.radius_yx,
            short_id=self.short_id,
            origin=self.origin,
            angle_deg=self.angle_deg,
        )

    def with_name(self, name: str) -> "image_mask_t":
        return image_mask_t(
            mask_id=self.mask_id,
            name=normalized_mask_name(name, fallback=self.name),
            enabled=self.enabled,
            shape=self.shape,
            center_yx=self.center_yx,
            radius_yx=self.radius_yx,
            short_id=self.short_id,
            origin=self.origin,
            angle_deg=self.angle_deg,
        )

    def with_center(self, center_yx: tuple[float, float]) -> "image_mask_t":
        return image_mask_t(
            mask_id=self.mask_id,
            name=self.name,
            enabled=self.enabled,
            shape=self.shape,
            center_yx=(float(center_yx[0]), float(center_yx[1])),
            radius_yx=self.radius_yx,
            short_id=self.short_id,
            origin=self.origin,
            angle_deg=self.angle_deg,
        )

    def with_radius(self, radius_yx: tuple[float, float]) -> "image_mask_t":
        return image_mask_t(
            mask_id=self.mask_id,
            name=self.name,
            enabled=self.enabled,
            shape=self.shape,
            center_yx=self.center_yx,
            radius_yx=(float(radius_yx[0]), float(radius_yx[1])),
            short_id=self.short_id,
            origin=self.origin,
            angle_deg=self.angle_deg,
        )

    def with_short_id(self, short_id: str) -> "image_mask_t":
        return image_mask_t(
            mask_id=self.mask_id,
            name=self.name,
            enabled=self.enabled,
            shape=self.shape,
            center_yx=self.center_yx,
            radius_yx=self.radius_yx,
            short_id=short_id,
            origin=self.origin,
            angle_deg=self.angle_deg,
        )

    def with_origin(self, origin: image_mask_origin_t) -> "image_mask_t":
        return image_mask_t(
            mask_id=self.mask_id,
            name=self.name,
            enabled=self.enabled,
            shape=self.shape,
            center_yx=self.center_yx,
            radius_yx=self.radius_yx,
            short_id=self.short_id,
            origin=origin,
            angle_deg=self.angle_deg,
        )

    def with_angle(self, angle_deg: float) -> "image_mask_t":
        return image_mask_t(
            mask_id=self.mask_id,
            name=self.name,
            enabled=self.enabled,
            shape=self.shape,
            center_yx=self.center_yx,
            radius_yx=self.radius_yx,
            short_id=self.short_id,
            origin=self.origin,
            angle_deg=normalized_mask_angle_deg(angle_deg),
        )

    def to_payload(self) -> dict:
        return {
            "mask_id": str(self.mask_id),
            "short_id": str(self.short_id),
            "name": str(self.name),
            "enabled": bool(self.enabled),
            "origin": str(self.origin),
            "shape": str(self.shape),
            "center_yx": tuple(self.center_yx),
            "radius_yx": tuple(self.radius_yx),
            "angle_deg": float(self.angle_deg),
        }

    @classmethod
    def from_payload(cls, payload) -> "image_mask_t | None":
        if isinstance(payload, image_mask_t):
            return payload.normalized()
        if not isinstance(payload, dict):
            return None
        mask = cls(
            mask_id=str(payload.get("mask_id", "")),
            short_id=str(payload.get("short_id", "")),
            name=str(payload.get("name", payload.get("mask_id", "mask"))),
            enabled=bool(payload.get("enabled", True)),
            origin=normalized_mask_origin(payload.get("origin", "manual")),
            shape="ellipse",
            center_yx=tuple(payload.get("center_yx", (0.0, 0.0))),
            radius_yx=tuple(payload.get("radius_yx", (1.0, 1.0))),
            angle_deg=payload.get("angle_deg", 0.0),
        )
        return mask.normalized()


@dataclass(frozen=True, slots=True)
class image_mask_snapshot_t:
    layer_key: str
    masks: tuple[image_mask_t, ...] = ()

    def enabled_masks(self) -> tuple[image_mask_t, ...]:
        return tuple(mask for mask in self.masks if bool(mask.enabled))

    def to_payload(self) -> tuple[dict, ...]:
        return tuple(mask.to_payload() for mask in self.masks)

    def enabled_payload(self) -> tuple[dict, ...]:
        return tuple(mask.to_payload() for mask in self.enabled_masks())


def normalized_masks(masks) -> tuple[image_mask_t, ...]:
    try:
        raw_masks = tuple(masks or ())
    except Exception:
        raw_masks = ()
    normalized: list[image_mask_t] = []
    seen_ids: set[str] = set()
    for raw_mask in raw_masks:
        mask = image_mask_t.from_payload(raw_mask)
        if mask is None or mask.mask_id in seen_ids:
            continue
        seen_ids.add(mask.mask_id)
        normalized.append(mask)
    return tuple(normalized)


def normalized_mask_short_id(value) -> str:
    text = "".join(ch for ch in str(value or "").strip().upper() if ch.isalnum())
    return text[:8]


def normalized_mask_name(value, *, fallback: str = "mask") -> str:
    text = " ".join(str(value or "").split())
    if not text:
        text = " ".join(str(fallback or "mask").split()) or "mask"
    return text[:MAX_IMAGE_MASK_NAME_LENGTH]


def normalized_mask_origin(value) -> image_mask_origin_t:
    text = str(value or "manual").strip().lower()
    return "auto" if text == "auto" else "manual"


def normalized_mask_angle_deg(value) -> float:
    try:
        angle = float(value)
    except Exception:
        return 0.0
    if not np.isfinite(angle):
        return 0.0
    return float((angle + 90.0) % 180.0 - 90.0)


__all__ = [
    "MAX_IMAGE_MASK_NAME_LENGTH",
    "image_mask_origin_t",
    "image_mask_shape_t",
    "image_mask_snapshot_t",
    "image_mask_t",
    "normalized_mask_origin",
    "normalized_mask_angle_deg",
    "normalized_mask_name",
    "normalized_mask_short_id",
    "normalized_masks",
]
