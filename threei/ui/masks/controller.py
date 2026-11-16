# Copyright (c) 2026 Sattarov T.N.
# Licensed under the MIT License
from __future__ import annotations

from threei.ui.common.operation_manager import job_t, submit

from collections.abc import Callable

from napari.layers import Image

from threei.ui.center_dependency_recompute_manager import (
    center_dependency_recompute_manager_t,
    target_center_changed_event_t,
)
from threei.ui.common.dock import add_tabbed_dock_widget
from threei.ui.common.viewer_component_base import viewer_component_t
from threei.ui.layers import image_layer_adapter_t
from threei.ui.masks.auto import (
    detect_bright_mask_candidates,
    image_mask_auto_params_t,
    normalized_image_mask_auto_mode,
)
from threei.ui.masks.edit import image_mask_edit_controller_t
from threei.ui.masks.model import image_mask_snapshot_t, image_mask_t
from threei.ui.masks.panel_widgets import (
    DEFAULT_MASK_HEIGHT_PX,
    DEFAULT_MASK_WIDTH_PX,
    image_mask_panel_widgets_t,
)
from threei.ui.masks.registry import image_mask_change_event_t, image_mask_registry_t
from threei.ui.masks.visual import image_mask_visual_owner_t


class image_mask_panel_controller_t(viewer_component_t):
    @classmethod
    def setup(cls, viewer, *, base_layer_resolver: Callable[[object], object] | None = None):
        existing = cls.get(viewer)
        if existing is not None:
            if base_layer_resolver is not None and existing._base_layer_resolver != base_layer_resolver:
                raise ValueError('Masks already initialized with a different base-layer resolver')
            return existing
        instance = cls(viewer, base_layer_resolver=base_layer_resolver)
        cls._instances[viewer] = instance
        return instance

    def __init__(self, viewer, *, base_layer_resolver: Callable[[object], object] | None = None) -> None:
        self.viewer = viewer
        self.registry = image_mask_registry_t.setup(viewer)
        self.center_dependency_manager = center_dependency_recompute_manager_t.get(
            viewer
        )
        self.widgets = image_mask_panel_widgets_t.create()
        self._disposed = False
        self._syncing_widgets = False
        self._selected_mask_id_by_layer_key: dict[str, str] = {}
        self._preview_mask: image_mask_t | None = None
        self._base_layer_resolver = base_layer_resolver
        self._visual_owner = image_mask_visual_owner_t(viewer)
        self._edit_controller = image_mask_edit_controller_t(
            viewer=self.viewer,
            edit_button=self.widgets.edit_button,
            active_layer_getter=self.current_layer,
            masks_getter=self.current_masks,
            selected_mask_id_getter=self.selected_mask_id,
            select_mask=self.select_mask_by_id,
            set_preview_mask=self.preview_mask,
            commit_mask=self.commit_mask,
            cancel_preview=self.cancel_mask_preview,
        )

        self.dock = add_tabbed_dock_widget(
            self.viewer,
            self.widgets.panel,
            area="left",
            name="masks",
            group="image",
            selected=False,
            accent="#d2d65c",
        )

        self._connect_widgets()
        self._connect_viewer_events()
        if self.center_dependency_manager is not None:
            self.center_dependency_manager.register_handler(self)
        self.registry.register_handler(self)
        self.refresh_layer_choices(preferred=self._resolved_base_layer(self.active_image_layer()))

        qt_window = getattr(self.viewer.window, "_qt_window", None)
        if qt_window is not None:
            qt_window.destroyed.connect(self._on_window_destroyed)

    def cleanup(self) -> None:
        if self._disposed:
            return
        self._disposed = True
        type(self).clear(self.viewer)
        if self.center_dependency_manager is not None:
            self.center_dependency_manager.unregister_handler(self)
        self.registry.unregister_handler(self)
        self._disconnect_viewer_events()
        self._edit_controller.cleanup()
        self._visual_owner.dispose()

    def dispose(self) -> None:
        self.cleanup()

    def current_layer(self):
        layer = getattr(self.widgets.layer_combo, "value", None)
        return layer if isinstance(layer, Image) else None

    def active_image_layer(self):
        layer = getattr(getattr(self.viewer.layers, "selection", None), "active", None)
        return layer if isinstance(layer, Image) else None

    def refresh_layer_choices(self, preferred=None) -> None:
        if self._disposed:
            return
        image_layers = self.image_layers()
        self._syncing_widgets = True
        try:
            if image_layers:
                self.widgets.layer_combo.choices = [
                    (str(getattr(layer, "name", "image") or "image"), layer)
                    for layer in image_layers
                ]
                target = self._preferred_layer(image_layers, preferred)
                if target is not None:
                    self.widgets.layer_combo.value = target
            else:
                self.widgets.layer_combo.choices = [("no image", None)]
                self.widgets.layer_combo.value = None
        finally:
            self._syncing_widgets = False
        self.sync_from_current_layer()

    def image_layers(self) -> list[Image]:
        return [layer for layer in self.viewer.layers if isinstance(layer, Image)]

    def on_image_masks_changed(self, event: image_mask_change_event_t) -> None:
        if self._disposed:
            return
        current = self.current_layer()
        current_key = self.registry.layer_key(current)
        if current_key and current_key == event.source_layer_key:
            self.sync_from_current_layer()

    def on_target_center_changed(self, event: target_center_changed_event_t) -> None:
        if self._disposed or str(event.phase) != "commit":
            return
        current = self.current_layer()
        current_key = self.registry.layer_key(current)
        if not current_key or current_key != str(event.source_layer_key or ""):
            return
        self._set_auto_controls_enabled(self._auto_available(current))

    def on_layer_inserted(self, event=None) -> None:
        layer = getattr(event, "value", None)
        preferred = layer if isinstance(layer, Image) else self.active_image_layer()
        self.refresh_layer_choices(preferred)

    def on_layer_removed(self, event=None) -> None:
        layer = getattr(event, "value", None)
        if isinstance(layer, Image):
            layer_key = self.registry.layer_key(layer)
            self._preview_mask = None
            self._selected_mask_id_by_layer_key.pop(layer_key, None)
            self._visual_owner.remove_source(source_layer_key=layer_key)
            self._edit_controller.cancel_edit_mode()
            self.registry.remove_layer(layer)
        self.refresh_layer_choices(preferred=self.active_image_layer())

    def on_active_layer_changed(self, event=None) -> None:
        del event
        self._edit_controller.cancel_edit_mode()
        preferred = self._resolved_base_layer(self.active_image_layer())
        self.refresh_layer_choices(preferred)

    def on_layer_choice_changed(self, *_args) -> None:
        if self._syncing_widgets:
            return
        self._edit_controller.cancel_edit_mode()
        selected = self.current_layer()
        resolved = self._resolved_base_layer(selected)
        if resolved is not selected and isinstance(resolved, Image):
            self._syncing_widgets = True
            try:
                self.widgets.layer_combo.value = resolved
            finally:
                self._syncing_widgets = False
        self.sync_from_current_layer()

    def on_mask_choice_changed(self, *_args) -> None:
        if self._syncing_widgets:
            return
        layer_key = self.registry.layer_key(self.current_layer())
        if layer_key:
            self._selected_mask_id_by_layer_key[layer_key] = str(
                self.widgets.mask_combo.value or ""
            )
        self.cancel_mask_preview()
        self.sync_from_current_layer()

    def on_add_clicked(self, *_args) -> None:
        layer = self.current_layer()
        if not isinstance(layer, Image):
            return
        center_yx = self._default_mask_center_yx(layer)
        radius_yx = self._default_mask_radius_yx(layer)
        mask = self.registry.add_mask(
            layer,
            center_yx=center_yx,
            radius_yx=radius_yx,
            enabled=True,
        )
        if mask is None:
            return
        layer_key = self.registry.layer_key(layer)
        self._selected_mask_id_by_layer_key[layer_key] = mask.mask_id
        self.sync_from_current_layer()

    def on_auto_clicked(self, *_args) -> None:
        layer = self.current_layer()
        if not isinstance(layer, Image):
            return
        adapter = image_layer_adapter_t(layer)
        target_center_yx = adapter.target_center_yx()
        if target_center_yx is None:
            return
        snapshot = self.registry.snapshot(layer)
        image = adapter.data_array()
        params = image_mask_auto_params_t(sigma_threshold=float(self.widgets.auto_threshold_sigma.value))
        mode = normalized_image_mask_auto_mode(self.widgets.auto_mode.value)
        task = lambda: detect_bright_mask_candidates(
            image,
            target_center_yx=target_center_yx,
            existing_masks=snapshot.masks,
            params=params,
            mode=mode,
        )
        apply = lambda candidates: self._apply_auto(layer, image, target_center_yx, snapshot, candidates)
        submit(self.viewer, None, job_t(("auto-masks", id(layer)), "Finding masks", task, apply, modal=True))

    def _apply_auto(self, layer, image, target_center_yx, snapshot, candidates):
        if self._disposed or layer not in self.viewer.layers:
            return
        adapter = image_layer_adapter_t(layer)
        if adapter.data_array() is not image or adapter.target_center_yx() != target_center_yx:
            return
        if self.registry.snapshot(layer) != snapshot:
            return
        if not candidates:
            return
        created = self.registry.add_masks(
            layer,
            tuple(candidate.to_payload() for candidate in candidates),
        )
        if not created:
            return
        layer_key = self.registry.layer_key(layer)
        self._selected_mask_id_by_layer_key[layer_key] = created[0].mask_id
        self.sync_from_current_layer()

    def on_delete_clicked(self, *_args) -> None:
        layer = self.current_layer()
        if not isinstance(layer, Image):
            return
        selected = self.selected_mask()
        if selected is None:
            return
        self._edit_controller.cancel_edit_mode()
        self.registry.remove_mask(layer, selected.mask_id)
        layer_key = self.registry.layer_key(layer)
        self._selected_mask_id_by_layer_key[layer_key] = ""
        self.sync_from_current_layer()

    def on_enabled_changed(self, *_args) -> None:
        if self._syncing_widgets:
            return
        selected = self.selected_mask()
        layer = self.current_layer()
        if selected is None or not isinstance(layer, Image):
            return
        self.registry.update_mask(
            layer,
            selected.with_enabled(bool(self.widgets.enabled.value)),
        )

    def on_show_masks_changed(self, *_args) -> None:
        if self._syncing_widgets:
            return
        visible = self._mask_overlays_visible()
        self._visual_owner.set_overlays_visible(visible)
        if not visible:
            self._preview_mask = None
            self._edit_controller.cancel_edit_mode()
        self._set_edit_control_enabled(self.selected_mask() is not None)
        if visible:
            self.sync_visuals()

    def on_name_editing_finished(self) -> None:
        if self._syncing_widgets:
            return
        selected = self.selected_mask()
        layer = self.current_layer()
        if selected is None or not isinstance(layer, Image):
            return
        updated = selected.with_name(str(self.widgets.name.value or ""))
        if updated.name == selected.name:
            self.sync_from_current_layer()
            return
        self.registry.update_mask(layer, updated)

    def on_size_changed(self, *_args) -> None:
        if self._syncing_widgets:
            return
        selected = self.selected_mask()
        layer = self.current_layer()
        if selected is None or not isinstance(layer, Image):
            return
        radius_y = max(0.5, 0.5 * float(self.widgets.height_px.value))
        radius_x = max(0.5, 0.5 * float(self.widgets.width_px.value))
        self.registry.update_mask(layer, selected.with_radius((radius_y, radius_x)))

    def on_angle_changed(self, *_args) -> None:
        if self._syncing_widgets:
            return
        selected = self.selected_mask()
        layer = self.current_layer()
        if selected is None or not isinstance(layer, Image):
            return
        self.registry.update_mask(
            layer,
            selected.with_angle(float(self.widgets.angle_deg.value)),
        )

    def on_edit_clicked(self, *_args) -> None:
        if not self._mask_overlays_visible():
            return
        self._edit_controller.on_edit_mask_clicked()

    def sync_from_current_layer(self) -> None:
        layer = self.current_layer()
        snapshot = self.registry.snapshot(layer)
        self._sync_mask_widgets(snapshot)
        self.sync_visuals()

    def sync_visuals(self) -> None:
        layer = self.current_layer()
        if not isinstance(layer, Image):
            self._visual_owner.clear()
            return
        snapshot = self._snapshot_for_visual(layer)
        self._visual_owner.sync(
            source_layer=layer,
            source_layer_key=snapshot.layer_key,
            masks=snapshot.masks,
            selected_mask_id=self.selected_mask_id(),
            visible=True,
        )

    def selected_mask_id(self) -> str:
        layer_key = self.registry.layer_key(self.current_layer())
        if not layer_key:
            return ""
        return str(self._selected_mask_id_by_layer_key.get(layer_key, "") or "")

    def selected_mask(self) -> image_mask_t | None:
        selected_id = self.selected_mask_id()
        for mask in self.current_masks():
            if mask.mask_id == selected_id:
                return mask
        return None

    def current_masks(self) -> tuple[image_mask_t, ...]:
        return tuple(self.registry.snapshot(self.current_layer()).masks)

    def select_mask_by_id(self, mask_id: str) -> None:
        layer_key = self.registry.layer_key(self.current_layer())
        target_id = str(mask_id or "")
        if not layer_key or not target_id:
            return
        masks = self.current_masks()
        if not any(mask.mask_id == target_id for mask in masks):
            return
        if self._selected_mask_id_by_layer_key.get(layer_key) == target_id:
            return
        self._preview_mask = None
        self._selected_mask_id_by_layer_key[layer_key] = target_id
        self.sync_from_current_layer()

    def preview_mask(self, mask: image_mask_t) -> None:
        normalized = mask.normalized()
        if normalized is None:
            return
        selected = self.selected_mask()
        if selected is None or normalized.mask_id != selected.mask_id:
            return
        self._preview_mask = normalized
        self.sync_visuals()

    def commit_mask(self, mask: image_mask_t) -> None:
        normalized = mask.normalized()
        if normalized is None:
            return
        selected = self.selected_mask()
        layer = self.current_layer()
        if selected is None or not isinstance(layer, Image):
            return
        if normalized.mask_id != selected.mask_id:
            return
        self._preview_mask = None
        self.registry.update_mask(layer, normalized)

    def cancel_mask_preview(self) -> None:
        if self._preview_mask is None:
            return
        self._preview_mask = None
        self.sync_visuals()

    def _connect_widgets(self) -> None:
        self.widgets.layer_combo.changed.connect(self.on_layer_choice_changed)
        self.widgets.mask_combo.changed.connect(self.on_mask_choice_changed)
        self.widgets.add_button.changed.connect(self.on_add_clicked)
        self.widgets.auto_button.changed.connect(self.on_auto_clicked)
        self.widgets.delete_button.changed.connect(self.on_delete_clicked)
        self.widgets.edit_button.changed.connect(self.on_edit_clicked)
        self.widgets.enabled.changed.connect(self.on_enabled_changed)
        self.widgets.show_masks.changed.connect(self.on_show_masks_changed)
        self.widgets.name.native.editingFinished.connect(self.on_name_editing_finished)
        self.widgets.width_px.changed.connect(self.on_size_changed)
        self.widgets.height_px.changed.connect(self.on_size_changed)
        self.widgets.angle_deg.changed.connect(self.on_angle_changed)

    def _connect_viewer_events(self) -> None:
        self.viewer.layers.events.inserted.connect(self.on_layer_inserted)
        self.viewer.layers.events.removed.connect(self.on_layer_removed)
        self.viewer.layers.selection.events.active.connect(self.on_active_layer_changed)

    def _disconnect_viewer_events(self) -> None:
        try:
            self.viewer.layers.events.inserted.disconnect(self.on_layer_inserted)
        except Exception:
            pass
        try:
            self.viewer.layers.events.removed.disconnect(self.on_layer_removed)
        except Exception:
            pass
        try:
            self.viewer.layers.selection.events.active.disconnect(self.on_active_layer_changed)
        except Exception:
            pass

    def _sync_mask_widgets(self, snapshot: image_mask_snapshot_t) -> None:
        masks = tuple(snapshot.masks)
        selected_id = self._resolved_selected_mask_id(snapshot)
        selected = next((mask for mask in masks if mask.mask_id == selected_id), None)
        self._syncing_widgets = True
        try:
            if masks:
                self.widgets.mask_combo.choices = [
                    (self._mask_label(mask), mask.mask_id)
                    for mask in masks
                ]
                self.widgets.mask_combo.value = selected_id
            else:
                self.widgets.mask_combo.choices = [("no masks", "")]
                self.widgets.mask_combo.value = ""
            self._set_mask_controls_enabled(selected is not None)
            self._set_auto_controls_enabled(self._auto_available(self.current_layer()))
            if selected is not None:
                self.widgets.name.value = str(selected.name)
                self.widgets.enabled.value = bool(selected.enabled)
                self.widgets.width_px.value = max(1.0, 2.0 * float(selected.radius_yx[1]))
                self.widgets.height_px.value = max(1.0, 2.0 * float(selected.radius_yx[0]))
                self.widgets.angle_deg.value = float(selected.angle_deg)
        finally:
            self._syncing_widgets = False

    def _set_mask_controls_enabled(self, enabled: bool) -> None:
        for widget in (
            self.widgets.mask_combo,
            self.widgets.name,
            self.widgets.enabled,
            self.widgets.width_px,
            self.widgets.height_px,
            self.widgets.angle_deg,
            self.widgets.delete_button,
        ):
            try:
                widget.enabled = bool(enabled)
            except Exception:
                pass
        self._set_edit_control_enabled(enabled)

    def _set_edit_control_enabled(self, enabled: bool) -> None:
        try:
            self.widgets.edit_button.enabled = bool(enabled) and self._mask_overlays_visible()
        except Exception:
            pass

    def _mask_overlays_visible(self) -> bool:
        return bool(getattr(self.widgets.show_masks, "value", True))

    def _set_auto_controls_enabled(self, enabled: bool) -> None:
        for widget in (
            self.widgets.auto_mode,
            self.widgets.auto_threshold_sigma,
            self.widgets.auto_button,
        ):
            try:
                widget.enabled = bool(enabled)
            except Exception:
                pass

    def _resolved_selected_mask_id(self, snapshot: image_mask_snapshot_t) -> str:
        layer_key = str(snapshot.layer_key or "")
        if not layer_key:
            return ""
        mask_ids = {mask.mask_id for mask in snapshot.masks}
        selected_id = str(self._selected_mask_id_by_layer_key.get(layer_key, "") or "")
        if selected_id not in mask_ids:
            selected_id = snapshot.masks[0].mask_id if snapshot.masks else ""
            self._selected_mask_id_by_layer_key[layer_key] = selected_id
        return selected_id

    def _snapshot_for_visual(self, layer) -> image_mask_snapshot_t:
        snapshot = self.registry.snapshot(layer)
        preview_mask = self._preview_mask
        selected_id = self.selected_mask_id()
        if preview_mask is None or not selected_id:
            return snapshot
        if preview_mask.mask_id != selected_id:
            return snapshot
        masks = tuple(
            preview_mask if mask.mask_id == selected_id else mask
            for mask in snapshot.masks
        )
        return image_mask_snapshot_t(snapshot.layer_key, masks)

    def _preferred_layer(self, image_layers: list[Image], preferred=None):
        if preferred in image_layers:
            return preferred
        current = self.current_layer()
        if current in image_layers:
            return current
        active = self.active_image_layer()
        if active in image_layers:
            return active
        return image_layers[0] if image_layers else None

    def _resolved_base_layer(self, layer):
        if not isinstance(layer, Image) or not callable(self._base_layer_resolver):
            return layer
        try:
            resolved = self._base_layer_resolver(layer)
        except Exception:
            return layer
        return resolved if isinstance(resolved, Image) else layer

    @staticmethod
    def _mask_label(mask: image_mask_t) -> str:
        suffix = "" if bool(mask.enabled) else " off"
        short_id = str(mask.short_id or "").strip()
        prefix = f"{short_id} " if short_id else ""
        return f"{prefix}{str(mask.name or 'mask')}{suffix}"

    @staticmethod
    def _auto_available(layer) -> bool:
        if not isinstance(layer, Image):
            return False
        adapter = image_layer_adapter_t(layer)
        if adapter.target_center_yx() is None:
            return False
        data = adapter.data_array()
        return data is not None and data.ndim == 2

    @staticmethod
    def _default_mask_center_yx(layer) -> tuple[float, float]:
        adapter = image_layer_adapter_t(layer)
        center = adapter.target_center_yx()
        if center is not None:
            return center
        image_center = adapter.image_center_yx()
        if image_center is not None:
            return image_center
        return (0.0, 0.0)

    @staticmethod
    def _default_mask_radius_yx(layer) -> tuple[float, float]:
        adapter = image_layer_adapter_t(layer)
        image_shape = adapter.image_shape_yx()
        radius_y = 0.5 * DEFAULT_MASK_HEIGHT_PX
        radius_x = 0.5 * DEFAULT_MASK_WIDTH_PX
        if image_shape is not None:
            radius_y = min(radius_y, max(1.0, 0.25 * float(image_shape[0])))
            radius_x = min(radius_x, max(1.0, 0.25 * float(image_shape[1])))
        return (float(radius_y), float(radius_x))

    def _on_window_destroyed(self, event=None) -> None:
        del event
        self.cleanup()


def setup_image_mask_panel(viewer, *, base_layer_resolver: Callable[[object], object] | None = None):
    return image_mask_panel_controller_t.setup(viewer, base_layer_resolver=base_layer_resolver)


__all__ = [
    "image_mask_panel_controller_t",
    "setup_image_mask_panel",
]
