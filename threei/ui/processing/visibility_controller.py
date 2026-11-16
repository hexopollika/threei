# Copyright (c) 2026 Sattarov T.N.
# Licensed under the MIT License
from __future__ import annotations

from threei.ui.common.dock import rebalance_visible_docks_by_content


class processing_visibility_controller_t:
    def __init__ (
        self,
        *,
        viewer = None,
        forest,
        layer_registry,
        sync_preview_target = None,
    ):
        self._viewer = viewer
        self._forest = forest
        self._layer_registry = layer_registry
        self._sync_preview_target = sync_preview_target

    def visible_node_ids (self):
        active = self._layer_registry.active_image_layer ()
        if active is None:
            return set ()

        active_id = self._layer_registry.ensure_layer_metadata (active)
        return self._forest.visible_node_ids_from_output_layer_id (active_id)

    def sync_visible_widgets (self) -> None:
        visible_node_ids = self.visible_node_ids ()
        for node in self._forest.nodes_by_id.values ():
            visible = node.node_id in visible_node_ids
            if node.dock is not None:
                node.dock.setVisible (visible)
            self._sync_widget_visibility (
                getattr (node, "widget", None),
                visible,
            )
        if callable (self._sync_preview_target):
            self._sync_preview_target ()
        self._rebalance_right_docks ()

    @staticmethod
    def _sync_widget_visibility (widget, visible: bool) -> None:
        visibility_callback = getattr (widget, "_pipeline_visibility_changed", None)
        if not callable (visibility_callback):
            return
        try:
            visibility_callback (bool (visible))
        except Exception:
            pass

    def _rebalance_right_docks (self) -> None:
        viewer = getattr (self, "_viewer", None)
        window = getattr (viewer, "window", None)
        rebalance_visible_docks_by_content (
            getattr (window, "_qt_window", None),
            area = "right",
        )
