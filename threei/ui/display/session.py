"""Restore editable display transforms without running them."""

from threei.ui.common.widget_state import snapshot, restore
from napari.utils.notifications import show_warning
from threei.ui.common.dock.lifecycle import remove_dock


def clear(manager):
    for record in tuple(manager._records_by_key.values()):
        manager._cleanup_record(record)
        remove_dock(manager.viewer, record.dock)
    manager.session_unavailable = []


def snapshot_records(manager, ids):
    records = list(getattr(manager, "session_unavailable", []))
    for record in manager._records_by_key.values():
        controller = record.widget._pipeline_panel.controller
        if controller.debounce_timer.isActive() or controller._preview_active:
            raise ValueError("Wait for display updates before saving")
        records.append(
            {
                "type": record.tool_type,
                "base": ids[id(record.source_layer)],
                "output": ids.get(id(record.output_layer)),
                "preview_size": record.preview_size,
                "ui": snapshot(record.widget),
                "algorithm_version": 1,
            }
        )
    return records


def restore_records(manager, records, layers, checkpoint=None):
    manager.session_unavailable = []
    for saved in records:
        if checkpoint is not None:
            checkpoint("Restoring display tools…")
        if (
            saved.get("algorithm_version") != 1
            or saved["type"] not in manager.panel_factory.PANEL_TYPES
        ):
            manager.session_unavailable.append(saved)
            show_warning(
                "Saved display transform is unavailable; its image and recipe are preserved without recomputation."
            )
            continue
        record = manager.ensure_tool_widget(layers[saved["base"]], saved["type"], saved)
        controller = record.widget._pipeline_panel.controller
        try:
            record.preview_size = saved["preview_size"]
            restore(record.widget, saved["ui"])
            record.widget()
            if saved["output"]:
                output = layers[saved["output"]]
                controller.output_name = output.name
                manager._on_output_layer(record, output)
            controller.session_idle = True
        finally:
            controller.session_restoring = False
