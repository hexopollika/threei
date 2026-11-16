# Copyright (c) 2026 Sattarov T.N.
# Licensed under the MIT License
from __future__ import annotations

from threei.ui.derived_image.contracts import (
    _payload_mapping_from,
    derived_image_compute_request_t,
    derived_image_request_payload_t,
)


class derived_image_panel_builder_t:
    @staticmethod
    def _initial_base_layer (base_layer, base_layer_getter = None):
        if callable (base_layer_getter):
            layer = base_layer_getter ()
            if layer is not None:
                return layer
        return base_layer

    @classmethod
    def output_name (cls, base_layer, output_suffix: str, base_layer_getter = None):
        initial_base_layer = cls._initial_base_layer (base_layer, base_layer_getter)
        if initial_base_layer is not None:
            layer_name = str (getattr (initial_base_layer, "name", "layer") or "layer")
            return f"{layer_name}-[{output_suffix}]"
        return f"layer-[{output_suffix}]"

    @classmethod
    def create_controller (
        cls,
        controller_cls,
        *,
        viewer,
        base_layer,
        output_suffix: str,
        on_output_layer,
        compute_manager = None,
        job_key = None,
        base_layer_getter = None,
        preview_size_getter = None,
        target_center_getter = None,
    ):
        output_name = cls.output_name (
            base_layer,
            output_suffix,
            base_layer_getter,
        )
        return controller_cls (
            viewer = viewer,
            base_layer = base_layer,
            output_name = output_name,
            on_output_layer = on_output_layer,
            compute_manager = compute_manager,
            job_key = job_key,
            base_layer_getter = base_layer_getter,
            preview_size_getter = preview_size_getter,
            target_center_getter = target_center_getter,
        )

    @staticmethod
    def submit_with_preview_size (
        controller,
        payload: dict | derived_image_request_payload_t,
    ):
        current_base_layer = controller.current_base_layer ()
        if current_base_layer is None:
            return False

        resolved_preview_size = controller.get_preview_size ()
        request = derived_image_compute_request_t (
            current_base_layer,
            resolved_preview_size,
            payload = _payload_mapping_from (payload),
        )
        controller.submit (request)
        return True


class derived_image_panel_base_t:
    controller_cls = None
    output_suffix = ""

    def __init__ (
        self,
        *,
        viewer,
        base_layer,
        on_output_layer,
        compute_manager = None,
        job_key = None,
        base_layer_getter = None,
        preview_size_getter = None,
        target_center_getter = None,
        mask_snapshot_getter = None,
    ):
        if self.controller_cls is None:
            raise ValueError ("controller_cls is not configured")

        self.controller = derived_image_panel_builder_t.create_controller (
            self.controller_cls,
            viewer = viewer,
            base_layer = base_layer,
            output_suffix = str (self.output_suffix),
            on_output_layer = on_output_layer,
            compute_manager = compute_manager,
            job_key = job_key,
            base_layer_getter = base_layer_getter,
            preview_size_getter = preview_size_getter,
            target_center_getter = target_center_getter,
        )
        self.mask_snapshot_getter = mask_snapshot_getter

    @classmethod
    def create (
        cls,
        viewer,
        base_layer,
        on_output_layer,
        compute_manager = None,
        job_key = None,
        base_layer_getter = None,
        preview_size_getter = None,
        target_center_getter = None,
        mask_snapshot_getter = None,
    ):
        panel = cls (
            viewer = viewer,
            base_layer = base_layer,
            on_output_layer = on_output_layer,
            compute_manager = compute_manager,
            job_key = job_key,
            base_layer_getter = base_layer_getter,
            preview_size_getter = preview_size_getter,
            target_center_getter = target_center_getter,
            mask_snapshot_getter = mask_snapshot_getter,
        )
        widget = panel.build_widget ()
        panel._attach_pipeline_callbacks (widget)
        return widget

    def build_widget (self):
        raise NotImplementedError

    def current_base_layer (self):
        return self.controller.current_base_layer ()

    def preview_size (self):
        return self.controller.get_preview_size ()

    def submit_request (self, request):
        self.controller.submit (request)

    def submit_with_preview_size (self, payload):
        return derived_image_panel_builder_t.submit_with_preview_size (self.controller, payload)

    def _attach_pipeline_callbacks (self, widget):
        widget._pipeline_panel = self
        widget._pipeline_cleanup = self.controller.cleanup
        mark_base_dirty = getattr (self.controller, "mark_base_dirty", None)
        if callable (mark_base_dirty):
            widget._pipeline_mark_base_dirty = mark_base_dirty
