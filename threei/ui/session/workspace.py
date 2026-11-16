"""Session composition: layers first, then owner-controlled state and graph bindings."""

from __future__ import annotations

from pathlib import Path
from uuid import uuid4
from weakref import WeakKeyDictionary
from typing import Any, Callable

import numpy as np
from napari.layers import Image
from threei.ui.layer_bundle.layer_snapshot import snapshot_layer, restore_layer
from threei.ui.layer_bundle.controller_registry import (
    snapshot_controllers,
    restore_controllers,
)
from threei.ui.layers.napari_layer_guard import napari_layer_insert_guard_t
from threei.ui.processing.controller import processing_manager_t
from threei.ui.processing import session as processing_session
from threei.ui.display.controller import display_manager_t
from threei.ui.display import session as display_session
from threei.ui.super_resolution.controller import super_resolution_panel_controller_t
from threei.ui.super_resolution import session as sr_session
from threei.ui.super_resolution.layer_queries import fits_image_layers
from threei.ui.common.operation_manager import operation_manager_t
from threei.ui.masks.controller import image_mask_panel_controller_t
from threei.ui.observation.restoration import restore as restore_observation
from threei.ui.psf import session as psf_session

_LAYER_IDS = WeakKeyDictionary()


def layer_id(layer):
    if layer not in _LAYER_IDS:
        _LAYER_IDS[layer] = str(uuid4())
    return _LAYER_IDS[layer]


def _replace_paths(value: Any, mapping: dict[str, str]) -> Any:
    if isinstance(value, str):
        return mapping.get(value, value)
    if isinstance(value, dict):
        return {key: _replace_paths(item, mapping) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_replace_paths(item, mapping) for item in value]
    return value


def capture(
    viewer, *, copy_arrays: bool = True, checkpoint: Callable[[str], None] | None = None
):
    if any(not isinstance(layer, Image) for layer in viewer.layers):
        raise ValueError(
            "This session version supports image layers; unsupported layers must be exported separately"
        )
    processing = processing_manager_t.get(viewer)
    display = display_manager_t.get(viewer)
    sr = super_resolution_panel_controller_t.get(viewer)
    if processing is None or display is None or sr is None:
        raise RuntimeError("Session saving requires a complete 3i workspace")
    for manager in (
        processing.compute_manager,
        display.compute_manager,
        sr.sr_manager.compute_manager,
    ):
        if manager.has_unsettled_work:
            raise ValueError(
                "Wait for running calculations to finish before saving a session"
            )
    operations = operation_manager_t.get(viewer)
    if operations is not None and operations.has_unsettled_work:
        raise ValueError("Wait for running calculations to finish before saving a session")
    ids = {id(layer): layer_id(layer) for layer in viewer.layers}
    layers, arrays = [], {}
    for index, layer in enumerate(viewer.layers, 1):
        if checkpoint is not None:
            checkpoint(f"Preparing image: {index} of {len(viewer.layers)}")
        key = ids[id(layer)]
        data = np.asarray(layer.data)
        arrays[key] = data.copy() if copy_arrays else data
        layers.append(
            {
                "id": key,
                "layer": snapshot_layer(layer, binary_diagnostics=True),
                "controllers": snapshot_controllers(viewer, layer),
            }
        )
    sources, paths, stamps = {}, {}, {}
    for layer in fits_image_layers(viewer):
        if checkpoint is not None:
            checkpoint("Preparing FITS sources…")
        path = str(layer.metadata["fits_path"])
        resolved = str(Path(path).resolve())
        if not Path(resolved).is_file():
            raise ValueError(f"Required FITS source is missing: {path}")
        existing = next(
            (key for key, value in sources.items() if value == resolved), None
        )
        key = existing or str(uuid4())
        sources[key] = resolved
        source_stat = Path(resolved).stat()
        stamps[key] = [source_stat.st_mtime_ns, source_stat.st_size]
        paths[path] = key
    state = capture_settings(viewer, ids)
    sr_session.validate_saved_sources(state["mfsr"], {ids[id(layer)]: layer for layer in viewer.layers})
    state.update(layers=layers, source_paths=paths, source_stamps=stamps)
    state["psf"] = psf_session.snapshot(viewer, ids, arrays, checkpoint)
    return state, arrays, sources


def capture_settings(viewer, ids):
    processing = processing_manager_t.get(viewer)
    display = display_manager_t.get(viewer)
    sr = super_resolution_panel_controller_t.get(viewer)
    selected = [ids[id(layer)] for layer in viewer.layers.selection]
    active = viewer.layers.selection.active
    masks = image_mask_panel_controller_t.get(viewer)
    if masks is None:
        raise RuntimeError("Session saving requires the masks controller")
    return {
        "filters": processing_session.snapshot_nodes(processing, ids),
        "display": display_session.snapshot_records(display, ids),
        "mfsr": sr_session.snapshot(sr, ids),
        "viewer": {
            "selected": selected,
            "active": ids.get(id(active)),
            "camera": {
                "center": list(viewer.camera.center),
                "zoom": viewer.camera.zoom,
                "angles": list(viewer.camera.angles),
                "perspective": viewer.camera.perspective,
            },
            "dims": {
                "ndisplay": viewer.dims.ndisplay,
                "order": list(viewer.dims.order),
                "current_step": list(viewer.dims.current_step),
            },
            "show_masks": bool(masks.widgets.show_masks.value),
        },
    }



def validate(state, arrays, sources):
    keys = [record["id"] for record in state["layers"]]
    psf_arrays = psf_session.validate(state.get("psf"), arrays, state["layers"],
                                      state["source_paths"], state.get("source_stamps", {}))
    if len(keys) != len(set(keys)) or set(keys) | psf_arrays != set(arrays):
        raise ValueError("Session layer IDs and arrays do not match")
    sr_session.validate_recipes(state["mfsr"])
    known = set(keys)
    for record in state["layers"]:
        data = arrays[record["id"]]
        if (
            list(data.shape) != record["layer"]["shape"]
            or str(data.dtype) != record["layer"]["dtype"]
        ):
            raise ValueError("Session layer shape/dtype mismatch")
    if any(key not in sources for key in state["source_paths"].values()):
        raise ValueError("Session FITS source is missing")
    for record in state["filters"] + state["display"]:
        if record["base"] not in known or (
            record["output"] is not None and record["output"] not in known
        ):
            raise ValueError("Session graph references a missing layer")
    for record in state["mfsr"]["nodes"] + [state["mfsr"]["panel"]]:
        references = record["inputs"] + list(record.get("outputs", {}))
        if record["reference"] is not None:
            references.append(record["reference"])
        if any(key not in known for key in references):
            raise ValueError("MFSR references a missing layer")
    dependencies = {}
    for record in state["filters"] + state["display"]:
        if record["output"] is not None:
            if record["output"] in dependencies:
                raise ValueError("Multiple recipes own the same output")
            dependencies[record["output"]] = {record["base"]}
    for record in state["mfsr"]["nodes"]:
        for output in record["outputs"]:
            if output in dependencies:
                raise ValueError("Multiple recipes own the same output")
            dependencies[output] = set(record["inputs"])
    available = known - set(dependencies)
    while dependencies:
        ready = {key for key, inputs in dependencies.items() if inputs <= available}
        if not ready:
            raise ValueError("Session processing graph contains a cycle")
        available.update(ready)
        for key in ready:
            del dependencies[key]
    if state["viewer"]["active"] is not None and state["viewer"]["active"] not in known:
        raise ValueError("Session active layer is missing")
    node_ids = [record["id"] for record in state["filters"] + state["mfsr"]["nodes"]]
    if len(node_ids) != len(set(node_ids)):
        raise ValueError("Duplicate session node IDs")
    if any(key not in known for key in state["viewer"]["selected"]):
        raise ValueError("Session selection references a missing layer")


def restore(
    viewer, state, arrays, sources, *, checkpoint: Callable[[str], None] | None = None
):
    validate(state, arrays, sources)
    mapping = {path: sources[key] for path, key in state["source_paths"].items()}
    layers = {}
    with napari_layer_insert_guard_t(viewer):
        for index, record in enumerate(state["layers"], 1):
            if checkpoint is not None:
                checkpoint(f"Restoring image: {index} of {len(state['layers'])}")
            payload = _replace_paths(record["layer"], mapping)
            layer = restore_layer(viewer, payload, arrays[record["id"]])
            _LAYER_IDS[layer] = record["id"]
            layers[record["id"]] = layer
        for record in state["layers"]:
            if checkpoint is not None:
                checkpoint("Restoring layer settings…")
            restore_controllers(viewer, layers[record["id"]], record["controllers"])
        sr_session.rebind_sources(state["mfsr"], layers)
        restore_recipes(viewer, state, layers, checkpoint)
    restore_view(viewer, state, layers)
    return layers


def restore_recipes(viewer, state, layers, checkpoint=None):
    processing_session.restore_nodes(
        processing_manager_t.get(viewer), state["filters"], layers, checkpoint
    )
    display_session.restore_records(
        display_manager_t.get(viewer), state["display"], layers, checkpoint
    )
    sr_session.restore(
        super_resolution_panel_controller_t.get(viewer),
        state["mfsr"],
        layers,
        checkpoint,
    )


def restore_view(viewer, state, layers):
    # Selection and camera events must not start restored algorithms.
    view = state["viewer"]
    viewer.layers.selection.clear()
    viewer.layers.selection.update(layers[key] for key in view["selected"])
    viewer.layers.selection.active = layers.get(view["active"])
    masks = image_mask_panel_controller_t.get(viewer)
    if masks is None:
        raise RuntimeError("Session restoration requires the masks controller")
    masks.widgets.show_masks.value = view["show_masks"]
    viewer.dims.ndisplay = view["dims"]["ndisplay"]
    viewer.dims.order = tuple(view["dims"]["order"])
    viewer.dims.current_step = tuple(view["dims"]["current_step"])
    for name, value in view["camera"].items():
        setattr(viewer.camera, name, value)
    # Activation of an MFSR result can select its recipe; restore saved panel last.
    ui = state["mfsr"]["panel"]
    sr_session.restore_panel(
        super_resolution_panel_controller_t.get(viewer), ui, layers
    )
    return layers


def restore_visuals(viewer, state, layers, checkpoint=None, *, arrays=None):
    try:
        restore_observation(viewer, layers.values(), checkpoint)
    finally:
        # Visiting saved image layers may select their MFSR recipes. Restore the
        # archived selection, camera and panel after all overlay jobs settle.
        restore_view(viewer, state, layers)
    if checkpoint is not None:
        checkpoint("Restoring PSF diagnostics…")
    psf_session.restore(viewer, state.get("psf"), arrays or {}, layers, checkpoint)
