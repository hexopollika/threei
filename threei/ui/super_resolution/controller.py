# Copyright (c) 2026 Sattarov T.N.
# Licensed under the MIT License
from __future__ import annotations

from threei.ui.super_resolution.layer_selection_controller import super_resolution_layer_selection_controller_t
from threei.ui.super_resolution.layer_queries import (
    find_reference_layer,
    fits_image_layers,
)
from threei.ui.super_resolution.lifecycle_controller import super_resolution_lifecycle_controller_t
from threei.ui.super_resolution.panel_widgets import create_sr_panel_widgets
from threei.ui.super_resolution.comparison import controller_t as comparison_controller_t
from threei.ui.super_resolution.mode_controller import mode_controller_t
from threei.ui.super_resolution.recommendation_controller import controller_t as recommendation_controller_t
from threei.ui.super_resolution.psf_readiness import psf_readiness_controller_t
from threei.ui.super_resolution.psf_inputs import psf_inputs_controller_t
from threei.ui.super_resolution.psf_provider import provider_t
from threei.ui.super_resolution.reference_context import context_t
from threei.ui.super_resolution.reference_controls import controller_t as reference_controls_controller_t
from threei.ui.super_resolution.result_controller import super_resolution_result_controller_t
from threei.ui.super_resolution.result_display import (
    finite_data_limits,
    image_center_yx,
)
from threei.ui.super_resolution.result_layers import upsert_image_layer
from threei.ui.super_resolution.result_metadata import set_sr_layer_metadata
from threei.ui.super_resolution.run_controller import super_resolution_run_controller_t
from threei.ui.super_resolution.runtime import (
    _normalize_var_to_err_policy,
    sr_widget_manager_t,
)
from threei.ui.super_resolution.task_request_builder import build_sr_task_request
from threei.ui.super_resolution.task_runner import run_sr_task
from threei.ui.common.dock import add_tabbed_dock_widget, scrollable_dock_content
from threei.ui.common.viewer_component_base import viewer_component_t
from threei.ui.masks.registry import image_mask_registry_t, image_mask_change_event_t
from threei.ui.super_resolution.image_masks_inputs import controller_t as image_masks_inputs_controller_t

try:
    from napari.utils.notifications import show_error, show_info, show_warning
except Exception:
    def show_error (message: str):
        return None

    def show_info (message: str):
        return None

    def show_warning (message: str):
        return None


class super_resolution_panel_controller_t (viewer_component_t):
    @classmethod
    def setup (cls, viewer, *, psf_provider: provider_t, reference_context: context_t, mask_registry: image_mask_registry_t | None = None):
        existing = cls.get (viewer)
        if existing is not None:
            if existing._psf_provider is not psf_provider or existing.reference_context is not reference_context:
                raise ValueError ('MFSR already initialized with different dependencies')
            if mask_registry is not None and existing.mask_registry is not mask_registry:
                raise ValueError("MFSR already initialized with a different mask registry")
            return existing
        instance = cls (viewer, psf_provider = psf_provider, reference_context = reference_context, mask_registry=mask_registry)
        cls._instances [viewer] = instance
        return instance

    def __init__ (self, viewer, *, psf_provider: provider_t, reference_context: context_t, mask_registry: image_mask_registry_t | None = None):
        self.viewer = viewer
        self._psf_provider = psf_provider
        self.reference_context = reference_context
        self.mask_registry = mask_registry if mask_registry is not None else image_mask_registry_t.get(viewer)
        self.image_masks_inputs = image_masks_inputs_controller_t(self.mask_registry.snapshot if self.mask_registry is not None else None)
        if self.mask_registry is not None:
            self.mask_registry.register_handler(self)
        self.sr_manager = sr_widget_manager_t (viewer)
        self.ui = create_sr_panel_widgets ()
        self._disposed = False
        self.comparison = comparison_controller_t(viewer, self.ui.compare_button)
        self.reference_controls = reference_controls_controller_t (
            reference_context, self.ui.output_mode_combo, self.ui.roi_spin,
        )

        self.layer_selection_controller = super_resolution_layer_selection_controller_t (
            viewer = self.viewer,
            fits_layer_getter = fits_image_layers,
            reference_context = reference_context,
            reference_combo = self.ui.reference_combo,
            layer_list = self.ui.layer_list,
            select_all_button = self.ui.select_all_button,
            clear_all_button = self.ui.clear_all_button,
            run_button = self.ui.run_button,
            status_label = self.ui.status,
        )
        self.lifecycle_controller = super_resolution_lifecycle_controller_t (
            viewer = self.viewer,
            sr_manager = self.sr_manager,
        )
        self.result_controller = super_resolution_result_controller_t (
            viewer = self.viewer,
            sr_manager = self.sr_manager,
            run_button = self.ui.run_button,
            status_label = self.ui.status,
            image_center_getter = image_center_yx,
            reference_layer_finder = find_reference_layer,
            display_limits_getter = finite_data_limits,
            upsert_image_layer = upsert_image_layer,
            set_sr_layer_metadata = set_sr_layer_metadata,
            show_error = show_error,
            show_info = show_info,
            show_warning = show_warning,
        )

        self.psf_inputs = psf_inputs_controller_t()
        self.psf_inputs.bind (psf_provider.kernel_snapshot, getattr(psf_provider, "image_masks_snapshot", None))
        self.run_controller = super_resolution_run_controller_t (
            viewer = self.viewer,
            sr_manager = self.sr_manager,
            layer_selection_controller = self.layer_selection_controller,
            widgets = self.ui,
            reference_context = reference_context,
            normalize_var_to_err_policy = _normalize_var_to_err_policy,
            build_request = build_sr_task_request,
            run_task = run_sr_task,
            psf_inputs = self.psf_inputs,
            image_masks_inputs = self.image_masks_inputs,
            on_result = self.result_controller.on_result,
            on_error = self.result_controller.on_error,
        )

        self.psf_readiness = psf_readiness_controller_t(viewer, self.ui.layer_list, self.ui.psf_detail)
        self.layer_selection_controller.add_selection_changed_callback(self.psf_readiness.refresh)
        self.psf_readiness.bind (psf_provider.readiness)
        self.recommendations = recommendation_controller_t(self.ui, self.layer_selection_controller)
        self.mode_controller = mode_controller_t(self)
        self.viewer.layers.selection.events.active.connect(self._on_active_result)
        qt_window = getattr (self.viewer.window, "_qt_window", None)
        if qt_window is not None:
            qt_window.destroyed.connect (self._on_window_destroyed)

        self.dock = add_tabbed_dock_widget (
            self.viewer,
            scrollable_dock_content(self.ui.panel, minimum_width_px=300),
            area = "right",
            name = "MFSR",
            group = "analysis",
            selected = False,
            accent = "#7fa6c7",
        )

    def _on_active_result(self, _event=None):
        from dataclasses import asdict
        from threei.ui.super_resolution.session import apply_recipe
        layer = self.viewer.layers.selection.active
        unavailable = bool(getattr(layer, "metadata", {}).get("session_recompute_unavailable"))
        self.ui.run_button.setEnabled(
            not unavailable and len(self.layer_selection_controller.checked_fits_layers()) >= 2
            and not self.sr_manager.compute_manager.has_unsettled_work)
        if unavailable:
            self.ui.status.setText("Saved MFSR algorithm is unavailable; recomputation disabled")
            return
        node_id = getattr(layer, "metadata", {}).get("sr_node_id")
        node = self.sr_manager.nodes_by_id.get(node_id) if isinstance(node_id, str) else None
        if node is None or not node.settings or node.params is None:
            self.psf_inputs.clear_recipe()
            self.image_masks_inputs.clear_recipe()
            return
        by_key = {str(id(item)): item for item in self.viewer.layers}
        if any(key not in by_key for key in node.input_layer_ids):
            return
        apply_recipe(self, asdict(node.params), node.settings,
                     [by_key[key] for key in node.input_layer_ids], by_key.get(node.reference_layer_id))

    def on_image_masks_changed(self, event: image_mask_change_event_t):
        if self._disposed or not event.affects_processing:
            return
        layers = self.layer_selection_controller.checked_fits_layers()
        if event.source_layer not in layers:
            return
        mask_getter = getattr(self._psf_provider, "image_masks_snapshot", None)
        psf_uses_masks = mask_getter is not None and mask_getter(event.source_layer) is not None
        node = self.sr_manager.nodes_by_id.get(self.sr_manager.latest_node_id or "")
        captured_uses_masks = node is not None and (
            node.settings.get("use_image_masks", False)
            or any(payload.get("image_masks") is not None for payload in node.settings.get("psf_inputs", ())))
        if not (self.ui.use_image_masks_checkbox.isChecked() or psf_uses_masks or captured_uses_masks):
            return
        self.sr_manager.task_cache.psf_preparation.clear()
        self.sr_manager.compute_manager.invalidate(self.sr_manager.job_key)
        self.sr_manager.latest_node_id = None
        self.ui.run_button.setEnabled(len(layers) >= 2)
        self.ui.status.setText("Image masks changed; rerun PSF where enabled, then MFSR.")
        self.psf_readiness.refresh()

    def cleanup (self):
        if self._disposed:
            return
        self._disposed = True
        type (self).clear (self.viewer)
        self.viewer.layers.selection.events.active.disconnect(self._on_active_result)
        self.comparison.cleanup()
        self.psf_readiness.cleanup()
        self.psf_inputs.cleanup()
        self.image_masks_inputs.cleanup()
        if self.mask_registry is not None:
            self.mask_registry.unregister_handler(self)
        self.mask_registry = None
        self.result_controller.cleanup ()
        self.recommendations.cleanup()
        self.mode_controller.cleanup ()
        self.run_controller.cleanup ()
        self.lifecycle_controller.cleanup ()
        self.layer_selection_controller.cleanup ()
        self.reference_controls.cleanup ()
        self.reference_context.cleanup ()
        self._psf_provider = None
        self.sr_manager.shutdown ()

    def dispose (self):
        self.cleanup ()

    def _on_window_destroyed (self, *_args):
        self.cleanup ()


def setup_sr_widget (viewer, *, psf_provider: provider_t, reference_context: context_t, mask_registry: image_mask_registry_t | None = None):
    return super_resolution_panel_controller_t.setup (
        viewer, psf_provider = psf_provider, reference_context = reference_context, mask_registry=mask_registry,
    )


__all__ = ["setup_sr_widget"]

