"""In-place session replacement with original-layer rollback and no extra viewer."""
from __future__ import annotations

from threei.ui.common.operation_manager import operation_manager_t

from dataclasses import dataclass
from typing import Any, Callable
from time import sleep

from napari import Viewer
from napari.layers import Image, Layer
from qtpy.QtCore import QEventLoop
from qtpy.QtWidgets import QApplication

from threei.ui.session import workspace
from threei.ui.layer_bundle.controller_registry import snapshot_controllers, restore_controllers
from threei.ui.layers.napari_layer_guard import napari_layer_insert_guard_t
from threei.ui.processing.controller import processing_manager_t
from threei.ui.processing import session as processing_session
from threei.ui.display import session as display_session
from threei.ui.display.controller import display_manager_t
from threei.ui.super_resolution.controller import super_resolution_panel_controller_t
from threei.ui.super_resolution import session as sr_session
from threei.ui.observation.controller import observation_controller_t
from threei.ui.psf.controller import psf_panel_controller_t
from threei.ui.psf import session as psf_session


def wait_for_idle(viewer: Viewer, checkpoint: Callable[[str], None] | None) -> None:
    processing = processing_manager_t.get(viewer)
    display = display_manager_t.get(viewer)
    sr = super_resolution_panel_controller_t.get(viewer)
    if processing is None or display is None or sr is None:
        raise RuntimeError("Session loading requires a complete 3i workspace")
    managers = (processing.compute_manager, display.compute_manager, sr.sr_manager.compute_manager)
    while True:
        if checkpoint is not None:
            checkpoint("Waiting for current calculations…")
        else:
            QApplication.processEvents(QEventLoop.ProcessEventsFlag.ExcludeUserInputEvents)
        controllers = [node.widget._pipeline_panel.controller for node in processing.forest.nodes_by_id.values()]
        controllers.extend(record.widget._pipeline_panel.controller for record in display._records_by_key.values())
        busy = any(manager.has_unsettled_work for manager in managers)
        psf = psf_panel_controller_t.get(viewer)
        busy |= psf is not None and psf.has_unsettled_work
        operations = operation_manager_t.get(viewer)
        busy |= operations is not None and operations.has_unsettled_work
        busy |= any(controller.debounce_timer.isActive() or controller._preview_active for controller in controllers)
        if not busy:
            return
        # Qt is pumped above, including cancel and queued result delivery; never join on the UI thread.
        sleep(0.01)


@dataclass(frozen=True, slots=True)
class _retained_layer_t:
    layer: Layer
    metadata: dict[str, Any]
    controllers: dict[str, dict]


class replacement_t:
    def __init__(self, viewer: Viewer):
        self.viewer = viewer
        processing = processing_manager_t.get(viewer)
        if processing is None:
            raise RuntimeError("Session replacement requires a complete workspace")
        node_key = processing.layer_registry.METADATA_NODE_KEY
        self.layers = tuple(
            _retained_layer_t(
                layer,
                {key: value for key, value in layer.metadata.items() if key != node_key},
                snapshot_controllers(viewer, layer) if isinstance(layer, Image) else {},
            )
            for layer in viewer.layers
        )
        ids = {id(item.layer): workspace.layer_id(item.layer) for item in self.layers}
        self.settings = workspace.capture_settings(viewer, ids)
        self.psf_arrays = {}
        self.settings["psf"] = psf_session.snapshot(viewer, ids, self.psf_arrays)
        self.dock_state = viewer.window._qt_window.saveState()

    def __enter__(self):
        self._canvas_widget = self.viewer.window._qt_viewer
        self._updates_enabled = self._canvas_widget.updatesEnabled()
        self._canvas_widget.setUpdatesEnabled(False)
        return self

    def __exit__(self, _exc_type, _exc, _traceback):
        self._canvas_widget.setUpdatesEnabled(self._updates_enabled)
        self._canvas_widget.update()
        return False

    def clear(self) -> None:
        psf_session.clear(self.viewer)
        observation = observation_controller_t.get(self.viewer)
        if observation is not None:
            observation.block_move_controller.cancel_move_mode()
            observation.settings_controller.cleanup()
        processing = processing_manager_t.get(self.viewer)
        # Remove graph owners first: removing output layers must not splice and recompute children.
        processing_session.clear(processing)
        display_session.clear(display_manager_t.get(self.viewer))
        self.viewer.layers.clear()
        sr_session.clear(super_resolution_panel_controller_t.get(self.viewer))

    def restore_docks(self) -> None:
        self.viewer.window._qt_window.restoreState(self.dock_state)

    def rollback(self, checkpoint: Callable[[str], None] | None) -> None:
        if checkpoint is not None:
            checkpoint("Restoring previous session…")
        self.clear()
        layers = {}
        with napari_layer_insert_guard_t(self.viewer, restore_active=False):
            for item in self.layers:
                if checkpoint is not None:
                    checkpoint("Restoring previous layers…")
                item.layer.metadata = dict(item.metadata)
                self.viewer.layers.append(item.layer)
                layers[workspace.layer_id(item.layer)] = item.layer
            for item in self.layers:
                restore_controllers(self.viewer, item.layer, item.controllers)
            workspace.restore_recipes(self.viewer, self.settings, layers, checkpoint)
        workspace.restore_view(self.viewer, self.settings, layers)
        self.restore_docks()
        workspace.restore_visuals(self.viewer, self.settings, layers, checkpoint, arrays=self.psf_arrays)
