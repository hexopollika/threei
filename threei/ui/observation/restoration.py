"""Materialize enabled archived overlays after layers and camera are restored."""
from __future__ import annotations

from typing import Callable, Iterable

from napari import Viewer
from napari.layers import Layer

from threei.ui.observation.controller import observation_controller_t


def restore(viewer: Viewer, layers: Iterable[Layer], checkpoint: Callable[[str], None] | None = None) -> None:
    controller = observation_controller_t.get(viewer)
    if controller is None:
        return
    selection = viewer.layers.selection
    selected, active = tuple(selection), selection.active
    try:
        for layer in layers:
            adapter = controller.layer_ui_state_controller.resolve_image_adapter(layer)
            if not adapter.is_valid:
                continue
            snapshot = controller.layer_ui_state_controller.layer_ui_state(adapter.layer_key)
            if snapshot is None or not snapshot.overlay_enabled:
                continue
            if checkpoint is not None:
                checkpoint("Restoring Observation…")
            # The normal build path resolves font, target override and render
            # settings from the active layer; settle it before advancing.
            selection.active = layer
            try:
                controller.build_actions_controller.rebuild_overlay_for_layer(
                    layer_adapter=adapter, update_status=False)
                controller.build_actions_controller.settle_restoration(checkpoint)
            except Exception:
                controller.build_actions_controller.cancel_restoration()
                raise
    finally:
        selection.clear()
        selection.update(layer for layer in selected if layer in viewer.layers)
        selection.active = active if active in viewer.layers else None
