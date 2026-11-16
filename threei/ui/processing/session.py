"""Processing forest persistence, owned by the processing context."""

from __future__ import annotations

from threei.ui.common.widget_state import snapshot, restore
from napari.utils.notifications import show_warning
from threei.ui.common.dock.lifecycle import remove_dock


def clear(manager):
    docks = [node.dock for node in manager.forest.nodes_by_id.values()]
    manager.node_lifecycle_controller.cleanup()
    for dock in docks:
        remove_dock(manager.viewer, dock)
    manager.session_unavailable = []


def snapshot_nodes(manager, ids):
    result = list(getattr(manager, "session_unavailable", []))
    for node in manager.forest.nodes_by_id.values():
        panel = node.widget._pipeline_panel
        controller = panel.controller
        if controller.debounce_timer.isActive() or controller._preview_active:
            raise ValueError(
                "Wait for filter updates to finish before saving the session"
            )
        output = manager.layer_registry.find_layer_by_id(node.output_layer_id)
        result.append(
            {
                "id": node.node_id,
                "type": node.filter_type,
                "base": ids[id(node.base_layer)],
                "output": ids[id(output)] if output is not None else None,
                "preview_size": manager.preview_state_controller.node_preview_size(
                    node
                ),
                "ui": snapshot(node.widget),
                "algorithm_version": (
                    node.widget._pipeline_panel_controller.algorithm_version
                    if node.filter_type in ("radial_profile", "denoise") else 1
                ),
            }
        )
    return result


def restore_nodes(manager, records, layers, checkpoint=None):
    manager.session_unavailable = [
        record
        for record in records
        if record.get("algorithm_version") not in (
            (1, 2, 3) if record["type"] == "denoise" else (1, 2) if record["type"] == "radial_profile" else (1,)
        )
        or record["type"] not in manager.filter_panel_factory.PANEL_TYPES
    ]
    pending = [
        record for record in records if record not in manager.session_unavailable
    ]
    if manager.session_unavailable:
        show_warning(
            "Some saved filters are unavailable. Their images and recipes are preserved; recomputation is disabled."
        )
    outputs = {record["output"] for record in pending if record["output"]}
    ready = set(layers) - outputs
    restored = []
    while pending:
        progress = False
        for record in tuple(pending):
            if record["base"] not in ready:
                continue
            if checkpoint is not None:
                checkpoint("Restoring filters…")
            base = layers[record["base"]]
            node = manager.node_lifecycle_controller.create_node(
                base_layer=base,
                base_layer_id=manager.layer_registry.ensure_layer_metadata(base),
                filter_type=record["type"],
                restore_state=record,
            )
            controller = node.widget._pipeline_panel.controller
            controller.session_restoring = True
            try:
                if record["type"] in ("radial_profile", "denoise"):
                    node.widget._pipeline_panel_controller.algorithm_version = record[
                        "algorithm_version"
                    ]
                manager.preview_state_controller.set_node_preview_size(
                    node, record["preview_size"]
                )
                if record["type"] == "denoise" and not any(
                    name == "tv_weight_units" for name, _value in record["ui"].get("values", [])
                ):
                    node.widget.tv_weight_units.value = "absolute"
                if record["type"] == "denoise":
                    saved_method = next(
                        (value for name, value in record["ui"].get("values", []) if name == "method"),
                        "nlm",
                    )
                    if saved_method in ("nlm+tv", "tv+nlm", "starlet", "bayes"):
                        node.widget.additional_modes.value = True
                restore(node.widget, record["ui"])
                manager.node_lifecycle_controller.submit_current_widget(node.widget)
                output = layers.get(record["output"])
                if output is not None:
                    controller.output_name = output.name
                    manager.node_lifecycle_controller.register_output_layer(
                        node, output
                    )
                controller.session_idle = True
            finally:
                controller.session_restoring = False
            # MAGS stays viewable but cannot be restarted while disabled in the app.
            if (
                getattr(getattr(node.widget, "mode", None), "value", None)
                == "ghost_aware"
            ):
                node.widget.enabled = False
                controller.session_locked = True
            restored.append(node)
            pending.remove(record)
            if record["output"]:
                ready.add(record["output"])
            progress = True
        if not progress:
            raise ValueError("Session filter graph has missing inputs or a cycle")
    return restored
