# Copyright (c) 2026 Sattarov T.N.
# Licensed under the MIT License
from __future__ import annotations

from collections.abc import Callable, Generator
from dataclasses import dataclass
from typing import Literal

import numpy as np

from threei.ui.masks.model import image_mask_t


image_mask_edit_operation_t = Literal["move", "resize"]
image_mask_resize_axes_t = Literal["x", "y", "both"]


@dataclass(slots=True, frozen=True)
class _image_mask_hit_t:
    operation: image_mask_edit_operation_t
    resize_axes: image_mask_resize_axes_t = "both"
    resize_sign_y: float = 0.0
    resize_sign_x: float = 0.0
    score: float = 0.0


@dataclass(slots=True, frozen=True)
class _image_mask_hit_target_t:
    mask: image_mask_t
    hit: _image_mask_hit_t


@dataclass(slots=True, frozen=True)
class _image_mask_drag_session_t:
    start_cursor_yx: tuple[float, float]
    start_mask: image_mask_t
    hit: _image_mask_hit_t


class image_mask_edit_controller_t:
    _ACTIVE_BUTTON_STYLE = "background-color: #ffaa00; color: black; font-weight: bold;"
    _MIN_RADIUS_PX = 0.5
    _DRAG_START_THRESHOLD_PX = 1.0

    def __init__(
        self,
        *,
        viewer,
        edit_button,
        active_layer_getter: Callable[[], object],
        masks_getter: Callable[[], tuple[image_mask_t, ...]],
        selected_mask_id_getter: Callable[[], str],
        select_mask: Callable[[str], None],
        set_preview_mask: Callable[[image_mask_t], None],
        commit_mask: Callable[[image_mask_t], None],
        cancel_preview: Callable[[], None],
    ) -> None:
        self._viewer = viewer
        self._edit_button = edit_button
        self._active_layer_getter = active_layer_getter
        self._masks_getter = masks_getter
        self._selected_mask_id_getter = selected_mask_id_getter
        self._select_mask = select_mask
        self._set_preview_mask = set_preview_mask
        self._commit_mask = commit_mask
        self._cancel_preview = cancel_preview
        self._active = False
        self._drag_session: _image_mask_drag_session_t | None = None
        self._drag_preview_active = False
        self._drag_connected = False
        self._interaction_layer = None
        self._connect_global_mouse_handler()
        self._sync_edit_button_state()

    def cleanup(self) -> None:
        self.cancel_edit_mode()
        if not self._drag_connected:
            return
        self._drag_connected = False
        try:
            self._viewer.mouse_drag_callbacks.remove(self._global_mouse_handler)
        except Exception:
            pass

    def on_edit_mask_clicked(self, *_args) -> None:
        next_active = not bool(self._active)
        if next_active:
            self._interaction_layer = self._active_layer()
            self._apply_pan_zoom_for_layer(self._interaction_layer, enabled=False)
        else:
            self._apply_pan_zoom_for_layer(self._interaction_layer, enabled=True)
            self._interaction_layer = None
        self._active = next_active
        self._update_cursor()
        self._sync_edit_button_state()

    def cancel_edit_mode(self) -> None:
        self._drag_session = None
        self._drag_preview_active = False
        self._active = False
        self._cancel_preview_safely()
        self._apply_pan_zoom_for_layer(self._interaction_layer, enabled=True)
        self._interaction_layer = None
        self._update_cursor()
        self._sync_edit_button_state()

    def is_dragging(self) -> bool:
        return self._drag_session is not None

    def _connect_global_mouse_handler(self) -> None:
        if self._drag_connected:
            return
        self._drag_connected = True
        try:
            self._viewer.mouse_drag_callbacks.append(self._global_mouse_handler)
        except Exception:
            self._drag_connected = False

    def _global_mouse_handler(self, viewer_ref, event) -> Generator[None, None, None]:
        del viewer_ref
        if not bool(self._active):
            return
        layer = self._interaction_layer if self._interaction_layer is not None else self._active_layer()
        if layer is None:
            return
        event_type = str(getattr(event, "type", "") or "")
        if event_type != "mouse_press" or not self._is_left_mouse_event(event):
            return
        start_cursor = self._event_data_yx(layer, event)
        if start_cursor is None:
            return
        target = self._hit_test_masks(
            self._masks(),
            selected_mask_id=self._selected_mask_id(),
            cursor_yx=start_cursor,
        )
        if target is None:
            return
        self._select_mask_id(target.mask.mask_id)
        self._drag_session = _image_mask_drag_session_t(
            start_cursor_yx=(float(start_cursor[0]), float(start_cursor[1])),
            start_mask=target.mask,
            hit=target.hit,
        )
        self._drag_preview_active = False
        self._mark_event_handled(event)
        yield
        while True:
            session = self._drag_session
            if session is None:
                break
            event_type = str(getattr(event, "type", "") or "")
            if event_type == "mouse_move":
                self._drag_active_mask(layer, event, commit=False)
                self._mark_event_handled(event)
                yield
                continue
            if event_type == "mouse_release":
                self._drag_active_mask(layer, event, commit=True)
                self._drag_session = None
                self._mark_event_handled(event)
                break
            yield

    def _drag_active_mask(self, layer, event, *, commit: bool) -> None:
        session = self._drag_session
        if session is None:
            return
        data_yx = self._event_data_yx(layer, event)
        if data_yx is None:
            return
        if not self._is_drag_started(session, data_yx):
            if self._drag_preview_active:
                self._drag_preview_active = False
                self._cancel_preview_safely()
            return
        mask = self._mask_for_drag(session, data_yx)
        if bool(commit):
            if mask == session.start_mask:
                self._drag_preview_active = False
                self._cancel_preview_safely()
                return
            self._drag_preview_active = False
            self._commit_mask(mask)
            return
        self._drag_preview_active = True
        self._set_preview_mask(mask)

    def _cancel_preview_safely(self) -> None:
        try:
            self._cancel_preview()
        except Exception:
            pass

    @classmethod
    def _is_drag_started(
        cls,
        session: _image_mask_drag_session_t,
        cursor_yx: tuple[float, float],
    ) -> bool:
        delta_y = float(cursor_yx[0]) - float(session.start_cursor_yx[0])
        delta_x = float(cursor_yx[1]) - float(session.start_cursor_yx[1])
        return float(np.hypot(delta_y, delta_x)) >= cls._DRAG_START_THRESHOLD_PX

    def _masks(self) -> tuple[image_mask_t, ...]:
        try:
            masks = tuple(self._masks_getter() or ())
        except Exception:
            return ()
        normalized: list[image_mask_t] = []
        seen_ids: set[str] = set()
        for mask in masks:
            try:
                item = mask.normalized()
            except Exception:
                item = None
            if item is None or item.mask_id in seen_ids:
                continue
            seen_ids.add(item.mask_id)
            normalized.append(item)
        return tuple(normalized)

    def _selected_mask_id(self) -> str:
        try:
            return str(self._selected_mask_id_getter() or "")
        except Exception:
            return ""

    def _select_mask_id(self, mask_id: str) -> None:
        try:
            self._select_mask(str(mask_id or ""))
        except Exception:
            pass

    @classmethod
    def _hit_test_masks(
        cls,
        masks: tuple[image_mask_t, ...],
        *,
        selected_mask_id: str,
        cursor_yx: tuple[float, float],
    ) -> _image_mask_hit_target_t | None:
        mask_list = tuple(masks)
        selected_id = str(selected_mask_id or "")
        selected = next((mask for mask in mask_list if mask.mask_id == selected_id), None)
        if selected is not None:
            hit = cls._hit_test_mask(selected, cursor_yx)
            if hit is not None:
                return _image_mask_hit_target_t(selected, hit)

        best: tuple[float, int, image_mask_t, _image_mask_hit_t] | None = None
        for index, mask in enumerate(mask_list):
            if mask.mask_id == selected_id:
                continue
            hit = cls._hit_test_mask(mask, cursor_yx)
            if hit is None:
                continue
            candidate = (float(hit.score), -int(index), mask, hit)
            if best is None or candidate[:2] < best[:2]:
                best = candidate
        if best is None:
            return None
        return _image_mask_hit_target_t(best[2], best[3])

    def _mask_for_drag(
        self,
        session: _image_mask_drag_session_t,
        current_cursor_yx: tuple[float, float],
    ) -> image_mask_t:
        hit = session.hit
        if hit.operation == "move":
            center_yx = self._center_for_drag(
                session.start_mask.center_yx,
                session.start_cursor_yx,
                current_cursor_yx,
            )
            return session.start_mask.with_center(center_yx)
        radius_yx = self._radius_for_resize(
            session.start_mask.radius_yx,
            session.start_cursor_yx,
            current_cursor_yx,
            hit,
            session.start_mask.angle_deg,
        )
        return session.start_mask.with_radius(radius_yx)

    @staticmethod
    def _center_for_drag(
        start_center_yx: tuple[float, float],
        start_cursor_yx: tuple[float, float],
        current_cursor_yx: tuple[float, float],
    ) -> tuple[float, float]:
        delta_y = float(current_cursor_yx[0]) - float(start_cursor_yx[0])
        delta_x = float(current_cursor_yx[1]) - float(start_cursor_yx[1])
        return (
            float(start_center_yx[0]) + delta_y,
            float(start_center_yx[1]) + delta_x,
        )

    @classmethod
    def _radius_for_resize(
        cls,
        start_radius_yx: tuple[float, float],
        start_cursor_yx: tuple[float, float],
        current_cursor_yx: tuple[float, float],
        hit: _image_mask_hit_t,
        angle_deg: float = 0.0,
    ) -> tuple[float, float]:
        radius_y = float(start_radius_yx[0])
        radius_x = float(start_radius_yx[1])
        delta_y = float(current_cursor_yx[0]) - float(start_cursor_yx[0])
        delta_x = float(current_cursor_yx[1]) - float(start_cursor_yx[1])
        local_y, local_x = cls._data_delta_to_local(
            delta_y,
            delta_x,
            angle_deg,
        )
        if hit.resize_axes in {"y", "both"}:
            radius_y += float(hit.resize_sign_y) * local_y
        if hit.resize_axes in {"x", "both"}:
            radius_x += float(hit.resize_sign_x) * local_x
        return (
            max(cls._MIN_RADIUS_PX, radius_y),
            max(cls._MIN_RADIUS_PX, radius_x),
        )

    @classmethod
    def _hit_test_mask(
        cls,
        mask: image_mask_t,
        cursor_yx: tuple[float, float],
    ) -> _image_mask_hit_t | None:
        center_y = float(mask.center_yx[0])
        center_x = float(mask.center_yx[1])
        radius_y = max(cls._MIN_RADIUS_PX, float(mask.radius_yx[0]))
        radius_x = max(cls._MIN_RADIUS_PX, float(mask.radius_yx[1]))
        delta_y = float(cursor_yx[0]) - center_y
        delta_x = float(cursor_yx[1]) - center_x

        if np.hypot(delta_y, delta_x) <= cls._center_hit_radius(radius_y, radius_x):
            score = float(np.hypot(delta_y, delta_x) / cls._center_hit_radius(radius_y, radius_x))
            return _image_mask_hit_t(operation="move", score=score)

        local_y, local_x = cls._data_delta_to_local(
            delta_y,
            delta_x,
            mask.angle_deg,
        )
        norm_y = local_y / radius_y
        norm_x = local_x / radius_x
        norm_distance = float(np.hypot(norm_y, norm_x))
        edge_tolerance = cls._edge_hit_tolerance(radius_y, radius_x)
        edge_delta = abs(norm_distance - 1.0)
        if edge_delta > edge_tolerance:
            return None

        axes = cls._resize_axes_for_edge(norm_y, norm_x)
        sign_y = -1.0 if norm_y < 0.0 else 1.0
        sign_x = -1.0 if norm_x < 0.0 else 1.0
        return _image_mask_hit_t(
            operation="resize",
            resize_axes=axes,
            resize_sign_y=sign_y,
            resize_sign_x=sign_x,
            score=float(edge_delta / edge_tolerance),
        )

    @staticmethod
    def _data_delta_to_local(
        delta_y: float,
        delta_x: float,
        angle_deg: float,
    ) -> tuple[float, float]:
        angle = np.deg2rad(float(angle_deg))
        cos_angle = float(np.cos(angle))
        sin_angle = float(np.sin(angle))
        local_x = cos_angle * float(delta_x) + sin_angle * float(delta_y)
        local_y = -sin_angle * float(delta_x) + cos_angle * float(delta_y)
        return local_y, local_x

    @staticmethod
    def _center_hit_radius(radius_y: float, radius_x: float) -> float:
        min_radius = max(1.0, min(float(radius_y), float(radius_x)))
        return min(8.0, max(3.0, 0.25 * min_radius))

    @staticmethod
    def _edge_hit_tolerance(radius_y: float, radius_x: float) -> float:
        min_radius = max(1.0, min(float(radius_y), float(radius_x)))
        return min(0.35, max(0.12, 6.0 / min_radius))

    @staticmethod
    def _resize_axes_for_edge(norm_y: float, norm_x: float) -> image_mask_resize_axes_t:
        abs_y = abs(float(norm_y))
        abs_x = abs(float(norm_x))
        if abs_x >= max(0.65, 1.5 * abs_y):
            return "x"
        if abs_y >= max(0.65, 1.5 * abs_x):
            return "y"
        return "both"

    def _active_layer(self):
        try:
            return self._active_layer_getter()
        except Exception:
            return None

    @staticmethod
    def _apply_pan_zoom_for_layer(layer, *, enabled: bool) -> None:
        if layer is None:
            return
        for attr_name in ("mouse_pan", "mouse_zoom"):
            try:
                setattr(layer, attr_name, bool(enabled))
            except Exception:
                pass

    def _update_cursor(self) -> None:
        cursor = getattr(self._viewer, "cursor", None)
        if cursor is None:
            return
        try:
            cursor.style = "crosshair" if self._active else "standard"
        except Exception:
            pass

    def _sync_edit_button_state(self) -> None:
        button = self._edit_button
        if button is None:
            return
        native = getattr(button, "native", None)
        if native is not None:
            try:
                native.setCheckable(True)
            except Exception:
                pass
            try:
                native.setChecked(bool(self._active))
            except Exception:
                pass
            try:
                native.setStyleSheet(self._ACTIVE_BUTTON_STYLE if self._active else "")
            except Exception:
                pass
        try:
            setattr(button, "_edit_checked", bool(self._active))
        except Exception:
            pass

    @staticmethod
    def _event_data_yx(layer, event) -> tuple[float, float] | None:
        try:
            data_pos = np.asarray(
                layer.world_to_data(event.position),
                dtype=np.float64,
            ).reshape(-1)
        except Exception:
            try:
                data_pos = np.asarray(event.position, dtype=np.float64).reshape(-1)
            except Exception:
                return None
        if data_pos.size < 2:
            return None
        return float(data_pos[-2]), float(data_pos[-1])

    @staticmethod
    def _is_left_mouse_event(event) -> bool:
        button = getattr(event, "button", None)
        if button is None:
            return True
        text = str(button).strip().lower()
        if text in {"1", "left", "mousebutton.leftbutton"}:
            return True
        try:
            return int(button) == 1
        except Exception:
            return False

    @staticmethod
    def _mark_event_handled(event) -> None:
        try:
            event.handled = True
        except Exception:
            pass


__all__ = [
    "image_mask_edit_controller_t",
]
