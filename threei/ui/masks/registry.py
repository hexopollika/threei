# Copyright (c) 2026 Sattarov T.N.
# Licensed under the MIT License
from __future__ import annotations

import logging
from dataclasses import dataclass
from uuid import uuid4

from threei.ui.common.viewer_component_base import viewer_component_t
from threei.ui.layers import image_layer_adapter_t
from threei.ui.masks.model import (
    image_mask_snapshot_t,
    image_mask_t,
    normalized_mask_origin,
    normalized_mask_short_id,
    normalized_masks,
)


logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class image_mask_change_event_t:
    source_layer: object | None
    source_layer_key: str
    snapshot: image_mask_snapshot_t
    affects_processing: bool = True


class image_mask_registry_t(viewer_component_t):
    def __init__(self, viewer) -> None:
        self.viewer = viewer
        self._disposed = False
        self._masks_by_layer_key: dict[str, tuple[image_mask_t, ...]] = {}
        self._handlers: list[object] = []
        self._removed_event = getattr(getattr(getattr(viewer, "layers", None), "events", None), "removed", None)
        if self._removed_event is not None:
            self._removed_event.connect(self._on_layer_removed)
        self._warned_handler_failure_ids: set[int] = set()
        qt_window = getattr(getattr(viewer, "window", None), "_qt_window", None)
        self._qt_window = qt_window
        if qt_window is not None:
            qt_window.destroyed.connect(self._on_window_destroyed)

    def cleanup(self) -> None:
        if self._disposed:
            return
        self._disposed = True
        if self.viewer is not None:
            type(self).clear(self.viewer)
        if self._qt_window is not None:
            try:
                self._qt_window.destroyed.disconnect(self._on_window_destroyed)
            except Exception:
                pass
        if self._removed_event is not None:
            self._removed_event.disconnect(self._on_layer_removed)
            self._removed_event = None
        self._masks_by_layer_key.clear()
        self._handlers.clear()
        self._warned_handler_failure_ids.clear()

    def dispose(self, *_args) -> None:
        self.cleanup()

    def _on_window_destroyed(self, *_args) -> None:
        self._qt_window = None
        self.cleanup()

    def register_handler(self, handler) -> None:
        if handler not in self._handlers:
            self._handlers.append(handler)

    def unregister_handler(self, handler) -> None:
        if handler in self._handlers:
            self._handlers.remove(handler)

    def layer_bundle_snapshot_for_layer(self, layer) -> dict | None:
        masks = self.snapshot(layer).to_payload()
        return {"schema_version": 1, "masks": list(masks)} if masks else None

    def restore_layer_bundle_snapshot(self, layer, payload: dict) -> None:
        if payload.get("schema_version") != 1 or not isinstance(payload.get("masks"), list):
            raise ValueError("Invalid Image Masks bundle snapshot")
        raw_masks = payload["masks"]
        masks = normalized_masks(raw_masks)
        if len(masks) != len(raw_masks):
            raise ValueError("Invalid or duplicate masks in bundle snapshot")
        self.replace_layer_masks(layer, masks)

    def snapshot(self, layer) -> image_mask_snapshot_t:
        layer_key = self.layer_key(layer)
        if not layer_key:
            return image_mask_snapshot_t("", ())
        return self.snapshot_for_layer_key(layer_key)

    def snapshot_for_layer_key(self, layer_key: str) -> image_mask_snapshot_t:
        key = str(layer_key or "")
        return image_mask_snapshot_t(
            key,
            tuple(self._masks_by_layer_key.get(key, ())),
        )

    def replace_layer_masks(self, layer, masks) -> image_mask_snapshot_t:
        layer_key = self.layer_key(layer)
        if not layer_key:
            return image_mask_snapshot_t("", ())
        next_masks = self._with_unique_short_ids(normalized_masks(masks))
        if next_masks:
            self._masks_by_layer_key[layer_key] = next_masks
        else:
            self._masks_by_layer_key.pop(layer_key, None)
        snapshot = self.snapshot_for_layer_key(layer_key)
        self._emit_change(layer, layer_key, snapshot)
        return snapshot

    def add_mask(
        self,
        layer,
        *,
        center_yx: tuple[float, float],
        radius_yx: tuple[float, float],
        enabled: bool = True,
        name: str = "",
        origin: str = "manual",
        angle_deg: float = 0.0,
    ) -> image_mask_t | None:
        layer_key = self.layer_key(layer)
        if not layer_key:
            return None
        current = list(self._masks_by_layer_key.get(layer_key, ()))
        mask_number = len(current) + 1
        mask = image_mask_t(
            mask_id=str(uuid4()),
            short_id=self._next_short_id(current),
            name=str(name or f"mask {mask_number}"),
            enabled=bool(enabled),
            origin=normalized_mask_origin(origin),
            shape="ellipse",
            center_yx=(float(center_yx[0]), float(center_yx[1])),
            radius_yx=(float(radius_yx[0]), float(radius_yx[1])),
            angle_deg=float(angle_deg),
        ).normalized()
        if mask is None:
            return None
        current.append(mask)
        self._masks_by_layer_key[layer_key] = tuple(current)
        self._emit_change(layer, layer_key, self.snapshot_for_layer_key(layer_key))
        return mask

    def add_masks(self, layer, masks) -> tuple[image_mask_t, ...]:
        layer_key = self.layer_key(layer)
        if not layer_key:
            return ()
        current = list(self._masks_by_layer_key.get(layer_key, ()))
        created: list[image_mask_t] = []
        try:
            raw_masks = tuple(masks or ())
        except Exception:
            raw_masks = ()
        for raw_mask in raw_masks:
            mask = self._new_mask_from_payload(raw_mask, current)
            if mask is None:
                continue
            current.append(mask)
            created.append(mask)
        if not created:
            return ()
        self._masks_by_layer_key[layer_key] = tuple(current)
        self._emit_change(layer, layer_key, self.snapshot_for_layer_key(layer_key))
        return tuple(created)

    def update_mask(self, layer, mask: image_mask_t) -> image_mask_t | None:
        normalized = mask.normalized()
        if normalized is None:
            return None
        layer_key = self.layer_key(layer)
        if not layer_key:
            return None
        current = tuple(self._masks_by_layer_key.get(layer_key, ()))
        normalized = self._normalized_update_mask(normalized, current)
        previous = next(
            (item for item in current if item.mask_id == normalized.mask_id),
            None,
        )
        next_masks = tuple(
            normalized if item.mask_id == normalized.mask_id else item
            for item in current
        )
        if next_masks == current:
            found = any(item.mask_id == normalized.mask_id for item in current)
            return normalized if found else None
        self._masks_by_layer_key[layer_key] = next_masks
        affects_processing = previous is None or (
            self._processing_signature(previous)
            != self._processing_signature(normalized)
        )
        self._emit_change(
            layer,
            layer_key,
            self.snapshot_for_layer_key(layer_key),
            affects_processing,
        )
        return normalized

    def remove_mask(self, layer, mask_id: str) -> None:
        layer_key = self.layer_key(layer)
        if not layer_key:
            return
        current = tuple(self._masks_by_layer_key.get(layer_key, ()))
        next_masks = tuple(mask for mask in current if mask.mask_id != str(mask_id))
        if next_masks == current:
            return
        if next_masks:
            self._masks_by_layer_key[layer_key] = next_masks
        else:
            self._masks_by_layer_key.pop(layer_key, None)
        self._emit_change(layer, layer_key, self.snapshot_for_layer_key(layer_key))

    def _on_layer_removed(self, event) -> None:
        self.remove_layer(event.value)

    def remove_layer(self, layer) -> None:
        layer_key = self.layer_key(layer)
        if not layer_key:
            return
        had_masks = layer_key in self._masks_by_layer_key
        self._masks_by_layer_key.pop(layer_key, None)
        if had_masks:
            self._emit_change(layer, layer_key, image_mask_snapshot_t(layer_key, ()))

    @staticmethod
    def layer_key(layer) -> str:
        adapter = image_layer_adapter_t(layer)
        if adapter.is_valid:
            return adapter.layer_key
        return ""

    @classmethod
    def _with_unique_short_ids(
        cls,
        masks: tuple[image_mask_t, ...],
    ) -> tuple[image_mask_t, ...]:
        result: list[image_mask_t] = []
        used: set[str] = set()
        for mask in masks:
            short_id = normalized_mask_short_id(mask.short_id)
            if not short_id or short_id in used:
                short_id = cls._next_short_id_from_used(used)
            used.add(short_id)
            result.append(mask.with_short_id(short_id))
        return tuple(result)

    @classmethod
    def _next_short_id(cls, masks: list[image_mask_t] | tuple[image_mask_t, ...]) -> str:
        used = {
            normalized_mask_short_id(mask.short_id)
            for mask in tuple(masks)
            if normalized_mask_short_id(mask.short_id)
        }
        return cls._next_short_id_from_used(used)

    @staticmethod
    def _next_short_id_from_used(used: set[str]) -> str:
        index = 1
        while True:
            short_id = f"M{index:02d}" if index < 100 else f"M{index}"
            if short_id not in used:
                return short_id
            index += 1

    def _new_mask_from_payload(self, payload, current: list[image_mask_t]) -> image_mask_t | None:
        if isinstance(payload, image_mask_t):
            raw = payload.to_payload()
        elif isinstance(payload, dict):
            raw = dict(payload)
        else:
            return None
        mask_number = len(current) + 1
        mask = image_mask_t(
            mask_id=str(raw.get("mask_id") or uuid4()),
            short_id=str(raw.get("short_id") or self._next_short_id(current)),
            name=str(raw.get("name") or f"mask {mask_number}"),
            enabled=bool(raw.get("enabled", True)),
            origin=normalized_mask_origin(raw.get("origin", "manual")),
            shape="ellipse",
            center_yx=tuple(raw.get("center_yx", (0.0, 0.0))),
            radius_yx=tuple(raw.get("radius_yx", (1.0, 1.0))),
            angle_deg=raw.get("angle_deg", 0.0),
        ).normalized()
        if mask is None:
            return None
        short_id = normalized_mask_short_id(mask.short_id)
        used = {
            normalized_mask_short_id(item.short_id)
            for item in current
            if normalized_mask_short_id(item.short_id)
        }
        if not short_id or short_id in used:
            short_id = self._next_short_id_from_used(used)
        return mask.with_short_id(short_id)

    def _normalized_update_mask(
        self,
        mask: image_mask_t,
        current: tuple[image_mask_t, ...],
    ) -> image_mask_t:
        previous = next(
            (item for item in current if item.mask_id == mask.mask_id),
            None,
        )
        used = {
            normalized_mask_short_id(item.short_id)
            for item in current
            if item.mask_id != mask.mask_id and normalized_mask_short_id(item.short_id)
        }
        short_id = normalized_mask_short_id(mask.short_id)
        if not short_id and previous is not None:
            short_id = normalized_mask_short_id(previous.short_id)
        if not short_id or short_id in used:
            short_id = self._next_short_id_from_used(used)
        return mask.with_short_id(short_id)

    def _emit_change(
        self,
        layer,
        layer_key: str,
        snapshot: image_mask_snapshot_t,
        affects_processing: bool = True,
    ) -> None:
        event = image_mask_change_event_t(
            source_layer=layer,
            source_layer_key=str(layer_key or ""),
            snapshot=snapshot,
            affects_processing=bool(affects_processing),
        )
        for handler in tuple(self._handlers):
            callback = getattr(handler, "on_image_masks_changed", None)
            if callable(callback):
                try:
                    callback(event)
                except Exception:
                    self._warn_handler_failure_once(handler)

    @staticmethod
    def _processing_signature(mask: image_mask_t) -> tuple:
        return (
            bool(mask.enabled),
            str(mask.shape),
            tuple(mask.center_yx),
            tuple(mask.radius_yx),
            float(mask.angle_deg),
        )

    def _warn_handler_failure_once(self, handler) -> None:
        handler_id = int(id(handler))
        if handler_id in self._warned_handler_failure_ids:
            return
        self._warned_handler_failure_ids.add(handler_id)
        logger.warning(
            "Image mask change handler failed: %r",
            handler,
            exc_info=True,
        )


__all__ = [
    "image_mask_change_event_t",
    "image_mask_registry_t",
]
