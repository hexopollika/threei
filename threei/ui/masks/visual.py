# Copyright (c) 2026 Sattarov T.N.
# Licensed under the MIT License
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import numpy as np

from threei.ui.masks.model import image_mask_t


@dataclass(slots=True)
class _image_mask_visual_item_t:
    outline: Any
    label: Any


@dataclass(slots=True)
class _image_mask_visual_record_t:
    source_layer: Any
    visual_layer: Any
    parent: Any
    nodes_by_mask_id: dict[str, _image_mask_visual_item_t] = field(default_factory=dict)
    visible_callback: Any | None = None
    visible: bool = True


class image_mask_visual_owner_t:
    def __init__(self, viewer=None) -> None:
        self._viewer = viewer
        self._records_by_source_key: dict[str, _image_mask_visual_record_t] = {}
        self._overlays_visible = True
        self._warned_unavailable = False

    def sync(
        self,
        *,
        source_layer,
        source_layer_key: str,
        masks: tuple[image_mask_t, ...],
        selected_mask_id: str = "",
        visible: bool = True,
        display_layer=None,
    ) -> bool:
        key = str(source_layer_key or "")
        if not key:
            return False
        if source_layer is None or not bool(visible):
            self.hide_source(source_layer_key=key)
            return True
        if not masks:
            self.remove_source(source_layer_key=key)
            return True

        visual_layer = display_layer if display_layer is not None else source_layer
        parent, transform = self._visual_parent_and_transform(visual_layer)
        if parent is None and visual_layer is not source_layer:
            visual_layer = source_layer
            parent, transform = self._visual_parent_and_transform(source_layer)
        if parent is None:
            self.hide_source(source_layer_key=key)
            self._warn_once("Vispy image masks are unavailable for the current layer.")
            return False

        try:
            record = self._record_for(key, source_layer, visual_layer, parent)
            record.visible = bool(visible)
            active_ids = set()
            for mask in tuple(masks):
                normalized = mask.normalized()
                if normalized is None:
                    continue
                active_ids.add(normalized.mask_id)
                self._sync_mask_node(
                    record,
                    normalized,
                    selected=normalized.mask_id == str(selected_mask_id or ""),
                    parent=parent,
                    transform=transform,
                    order=self._mask_order(parent, visual_layer),
                )
            self._remove_stale_nodes(record, active_ids)
            self._sync_source_visibility(key)
        except Exception as exc:
            self.remove_source(source_layer_key=key)
            self._warn_once(f"Vispy image masks failed: {exc!r}")
            return False
        return True

    def set_overlays_visible(self, visible: bool) -> None:
        self._overlays_visible = bool(visible)
        for key in tuple(self._records_by_source_key):
            self._sync_source_visibility(key)

    def hide_source(self, *, source_layer_key: str) -> None:
        record = self._records_by_source_key.get(str(source_layer_key or ""))
        if record is None:
            return
        for item in tuple(record.nodes_by_mask_id.values()):
            self._set_item_visible(item, False)

    def remove_source(self, *, source_layer_key: str) -> None:
        record = self._records_by_source_key.pop(str(source_layer_key or ""), None)
        if record is None:
            return
        self._disconnect_visual_visibility(record)
        for item in tuple(record.nodes_by_mask_id.values()):
            self._detach_item(item)
        record.nodes_by_mask_id.clear()

    def clear(self) -> None:
        for key in tuple(self._records_by_source_key):
            self.remove_source(source_layer_key=key)

    def dispose(self) -> None:
        self.clear()

    def _sync_mask_node(
        self,
        record: _image_mask_visual_record_t,
        mask: image_mask_t,
        selected: bool,
        parent,
        transform,
        order: float,
    ) -> None:
        pos = self._ellipse_outline_xy(mask)
        color = self._mask_color(mask, selected)
        width = 3.0 if selected else 2.0
        label_text = self._label_text(mask)
        label_pos = self._label_position_xy(mask)
        font_size = self._label_font_size(mask, selected)
        item = record.nodes_by_mask_id.get(mask.mask_id)
        if item is None:
            item = _image_mask_visual_item_t(
                outline=self._create_line_node(pos, color, width),
                label=self._create_text_node(
                    label_text,
                    label_pos,
                    color,
                    font_size,
                    selected,
                ),
            )
            record.nodes_by_mask_id[mask.mask_id] = item
        else:
            self._update_line_node(item.outline, pos, color, width)
            self._update_text_node(
                item.label,
                label_text,
                label_pos,
                color,
                font_size,
                selected,
            )
        self._prepare_node(item.outline, parent, transform, order)
        self._prepare_node(item.label, parent, transform, order + 0.01)

    def _remove_stale_nodes(
        self,
        record: _image_mask_visual_record_t,
        active_ids: set[str],
    ) -> None:
        for mask_id in tuple(record.nodes_by_mask_id):
            if mask_id in active_ids:
                continue
            item = record.nodes_by_mask_id.pop(mask_id)
            self._detach_item(item)

    def _record_for(
        self,
        source_layer_key: str,
        source_layer,
        visual_layer,
        parent,
    ) -> _image_mask_visual_record_t:
        key = str(source_layer_key or "")
        record = self._records_by_source_key.get(key)
        if record is not None and record.parent is not parent:
            self.remove_source(source_layer_key=key)
            record = None
        if record is None:
            record = _image_mask_visual_record_t(
                source_layer,
                visual_layer,
                parent,
                visible_callback=self._connect_visual_visibility(key, visual_layer),
            )
            self._records_by_source_key[key] = record
        elif record.source_layer is not source_layer or record.visual_layer is not visual_layer:
            self._disconnect_visual_visibility(record)
            record.source_layer = source_layer
            record.visual_layer = visual_layer
            record.visible_callback = self._connect_visual_visibility(key, visual_layer)
        else:
            record.source_layer = source_layer
            record.visual_layer = visual_layer
        record.parent = parent
        return record

    def _connect_visual_visibility(self, source_layer_key: str, visual_layer):
        events = getattr(visual_layer, "events", None)
        visible_event = getattr(events, "visible", None)
        connect = getattr(visible_event, "connect", None)
        if not callable(connect):
            return None

        def _on_visible_changed(_event=None, *, key=str(source_layer_key)) -> None:
            self._sync_source_visibility(key)

        try:
            connect(_on_visible_changed)
            return _on_visible_changed
        except Exception:
            return None

    def _disconnect_visual_visibility(self, record: _image_mask_visual_record_t) -> None:
        callback = record.visible_callback
        if callback is None:
            return
        visible_event = getattr(getattr(record.visual_layer, "events", None), "visible", None)
        disconnect = getattr(visible_event, "disconnect", None)
        if callable(disconnect):
            try:
                disconnect(callback)
            except Exception:
                pass

    def _sync_source_visibility(self, source_layer_key: str) -> None:
        record = self._records_by_source_key.get(str(source_layer_key or ""))
        if record is None:
            return
        visible = (
            bool(self._overlays_visible)
            and bool(record.visible)
            and self._layer_visible(record.visual_layer)
        )
        for item in tuple(record.nodes_by_mask_id.values()):
            self._set_item_visible(item, visible)

    def _visual_parent_and_transform(self, source_layer) -> tuple[Any | None, Any | None]:
        if source_layer is None:
            return None, None
        visual_node = self._visual_node_for_layer(self._layer_to_visual(), source_layer)
        parent = getattr(visual_node, "parent", None)
        if parent is None:
            return None, None
        return parent, getattr(visual_node, "transform", None)

    def _layer_to_visual(self) -> dict:
        viewer = self._viewer
        for path in (
            ("window", "_qt_viewer", "canvas", "layer_to_visual"),
            ("window", "_qt_viewer", "layer_to_visual"),
        ):
            value = self._nested_attr(viewer, path)
            if isinstance(value, dict):
                return value
        return {}

    def _mask_order(self, parent, source_layer) -> float:
        visual_node = self._visual_node_for_layer(self._layer_to_visual(), source_layer)
        try:
            if visual_node is not None and getattr(visual_node, "parent", None) is parent:
                return float(getattr(visual_node, "order")) + 0.8
        except Exception:
            pass
        return 0.8

    @staticmethod
    def _visual_node_for_layer(layer_to_visual: dict, layer):
        if layer is None or not isinstance(layer_to_visual, dict):
            return None
        try:
            vispy_layer = layer_to_visual.get(layer)
        except Exception:
            vispy_layer = None
        node = getattr(vispy_layer, "node", None)
        return node if node is not None else vispy_layer

    @staticmethod
    def _ellipse_outline_xy(mask: image_mask_t) -> np.ndarray:
        center_y = float(mask.center_yx[0])
        center_x = float(mask.center_yx[1])
        radius_y = max(1.0e-6, float(mask.radius_yx[0]))
        radius_x = max(1.0e-6, float(mask.radius_yx[1]))
        angles = np.linspace(0.0, 2.0 * np.pi, 129, dtype=np.float64)
        local_y = radius_y * np.sin(angles)
        local_x = radius_x * np.cos(angles)
        angle = np.deg2rad(float(mask.angle_deg))
        cos_angle = float(np.cos(angle))
        sin_angle = float(np.sin(angle))
        x = center_x + cos_angle * local_x - sin_angle * local_y
        y = center_y + sin_angle * local_x + cos_angle * local_y
        return np.stack((x, y), axis=1).astype(np.float32)

    @staticmethod
    def _mask_color(mask: image_mask_t, selected: bool):
        if not bool(mask.enabled):
            return (0.55, 0.55, 0.55, 0.8)
        if bool(selected):
            return "cyan"
        return "yellow"

    @staticmethod
    def _label_text(mask: image_mask_t) -> str:
        name = str(mask.name or "mask").strip()
        if len(name) > 32:
            name = f"{name[:29]}..."
        short_id = str(mask.short_id or "").strip()
        return f"{short_id} {name}".strip()

    @staticmethod
    def _label_position_xy(mask: image_mask_t) -> tuple[float, float]:
        outline = image_mask_visual_owner_t._ellipse_outline_xy(mask)
        top_index = int(np.argmin(outline[:, 1]))
        return float(outline[top_index, 0]), float(outline[top_index, 1])

    @staticmethod
    def _label_font_size(mask: image_mask_t, selected: bool) -> float:
        radius_y = max(0.5, float(mask.radius_yx[0]))
        radius_x = max(0.5, float(mask.radius_yx[1]))
        equivalent_diameter = 2.0 * float(np.sqrt(radius_y * radius_x))
        size = 10.0 + 1.5 * float(np.log2(max(1.0, equivalent_diameter / 16.0)))
        if selected:
            size += 1.0
        return float(np.clip(size, 10.0, 19.0 if selected else 18.0))

    @staticmethod
    def _create_line_node(pos: np.ndarray, color, width: float):
        from vispy.scene.visuals import Line

        return Line(
            pos=pos,
            color=color,
            width=max(1, int(round(float(width)))),
            connect="strip",
            method="agg",
            antialias=True,
        )

    @staticmethod
    def _create_text_node(
        text: str,
        pos: tuple[float, float],
        color,
        font_size: float,
        selected: bool,
    ):
        from vispy.scene.visuals import Text

        return Text(
            text=str(text),
            pos=tuple(pos),
            color=color,
            font_size=float(font_size),
            bold=bool(selected),
            anchor_x="center",
            anchor_y="bottom",
        )

    @staticmethod
    def _update_line_node(node, pos: np.ndarray, color, width: float) -> None:
        set_data = getattr(node, "set_data", None)
        if callable(set_data):
            set_data(
                pos=pos,
                color=color,
                width=max(1, int(round(float(width)))),
                connect="strip",
            )
            return
        node.pos = pos
        node.color = color
        node.width = max(1, int(round(float(width))))
        node.connect = "strip"

    @staticmethod
    def _update_text_node(
        node,
        text: str,
        pos: tuple[float, float],
        color,
        font_size: float,
        selected: bool,
    ) -> None:
        node.text = str(text)
        node.pos = tuple(pos)
        node.color = color
        node.font_size = float(font_size)
        node.bold = bool(selected)

    @classmethod
    def _prepare_node(cls, node, parent, transform, order: float) -> None:
        try:
            if getattr(node, "parent", None) is not parent:
                node.parent = parent
        except Exception:
            pass
        try:
            node.order = float(order)
        except Exception:
            pass
        if transform is not None:
            try:
                node.transform = transform
            except Exception:
                pass

    @staticmethod
    def _set_node_visible(node, visible: bool) -> None:
        try:
            node.visible = bool(visible)
        except Exception:
            pass

    @classmethod
    def _set_item_visible(cls, item: _image_mask_visual_item_t, visible: bool) -> None:
        cls._set_node_visible(item.outline, visible)
        cls._set_node_visible(item.label, visible)

    @staticmethod
    def _detach_node(node) -> None:
        try:
            node.parent = None
        except Exception:
            pass

    @classmethod
    def _detach_item(cls, item: _image_mask_visual_item_t) -> None:
        cls._detach_node(item.outline)
        cls._detach_node(item.label)

    @staticmethod
    def _layer_visible(layer) -> bool:
        try:
            return bool(getattr(layer, "visible", True))
        except Exception:
            return True

    @staticmethod
    def _nested_attr(obj, path):
        value = obj
        for name in tuple(path):
            value = getattr(value, name, None)
            if value is None:
                return None
        return value

    def _warn_once(self, message: str) -> None:
        if self._warned_unavailable:
            return
        self._warned_unavailable = True
        try:
            print(message)
        except Exception:
            pass


__all__ = [
    "image_mask_visual_owner_t",
]
