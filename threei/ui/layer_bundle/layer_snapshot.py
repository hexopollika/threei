# Copyright (c) 2026 Sattarov T.N.
# Licensed under the MIT License
from __future__ import annotations

from typing import Any

import numpy as np

from threei.ui.common.json_data import SKIP, json_safe, json_safe_mapping
from threei.ui.layers.napari_layer_guard import napari_layer_insert_guard_t
from threei.spatial_reference import (
    SPATIAL_REFERENCE_METADATA_KEY,
    spatial_reference_payload_from_metadata,
)


def snapshot_layer(layer, *, binary_diagnostics: bool = False) -> dict[str, Any]:
    data = np.asarray(getattr(layer, "data"))
    source_metadata = getattr(layer, "metadata", {}) or {}
    metadata = _metadata(source_metadata, binary_diagnostics)
    spatial_reference = spatial_reference_payload_from_metadata(source_metadata)
    if spatial_reference is not None:
        metadata[SPATIAL_REFERENCE_METADATA_KEY] = spatial_reference
    return {
        "name": str(getattr(layer, "name", "layer") or "layer"),
        "metadata": metadata,
        "shape": [int(item) for item in data.shape],
        "dtype": str(data.dtype),
        "scale": _safe_attr(layer, "scale"),
        "translate": _safe_attr(layer, "translate"),
        "rotate": _safe_attr(layer, "rotate"),
        "shear": _safe_attr(layer, "shear"),
        "affine": _safe_affine(layer),
        "colormap": _colormap_name(layer),
        "contrast_limits": _safe_attr(layer, "contrast_limits"),
        "contrast_limits_range": _safe_attr(layer, "contrast_limits_range"),
        "gamma": _safe_attr(layer, "gamma"),
        "interpolation2d": _safe_attr(layer, "interpolation2d"),
        "interpolation3d": _safe_attr(layer, "interpolation3d"),
        "rgb": _safe_attr(layer, "rgb"),
        "opacity": _safe_attr(layer, "opacity"),
        "blending": _safe_attr(layer, "blending"),
        "visible": _safe_attr(layer, "visible"),
    }


def restore_layer(viewer, layer_payload: dict[str, Any], data):
    payload = dict(layer_payload or {})
    metadata = _metadata(payload.get("metadata", {}) or {}, True)
    kwargs = {
        "name": str(payload.get("name", "layer") or "layer"),
        "metadata": metadata,
    }
    for key in ("scale", "translate", "rotate", "shear", "affine", "colormap",
                "gamma", "interpolation2d", "interpolation3d", "rgb",
                "contrast_limits", "opacity", "blending", "visible"):
        value = payload.get(key)
        if value is not None:
            kwargs[key] = value
    with napari_layer_insert_guard_t(viewer):
        layer = viewer.add_image(np.asarray(data), **kwargs)
    try:
        _set_layer_attr(layer, "contrast_limits_range", payload.get("contrast_limits_range"))
        _set_layer_attr(layer, "contrast_limits", payload.get("contrast_limits"))
    except Exception:
        viewer.layers.remove(layer)
        raise
    return layer


def _metadata(source: dict, binary_diagnostics: bool) -> dict:
    if not binary_diagnostics or 'sr_psf_diagnostics' not in source:
        return json_safe_mapping(source)
    from threei.processing.sr_psf_diagnostics import decode, encode

    metadata = json_safe_mapping({key: value for key, value in source.items()
                                  if key != 'sr_psf_diagnostics'})
    metadata['sr_psf_diagnostics'] = [encode(decode(value), binary=True)
                                      for value in source['sr_psf_diagnostics']]
    return metadata


def _safe_attr(layer, name: str):
    try:
        return _json_safe_or_none(getattr(layer, name))
    except Exception:
        return None


def _safe_affine(layer):
    affine = getattr(layer, "affine", None)
    if affine is None:
        return None
    matrix = getattr(affine, "affine_matrix", None)
    if matrix is not None:
        return _json_safe_or_none(matrix)
    return _json_safe_or_none(affine)


def _colormap_name(layer) -> str | None:
    colormap = getattr(layer, "colormap", None)
    name = getattr(colormap, "name", None)
    if isinstance(name, str) and name:
        return name
    if isinstance(colormap, str) and colormap:
        return colormap
    return None


def _json_safe_or_none(value):
    safe_value = json_safe(value)
    return None if safe_value is SKIP else safe_value


def _set_layer_attr(layer, name: str, value) -> None:
    if value is None:
        return
    setattr(layer, name, value)


__all__ = [
    "restore_layer",
    "snapshot_layer",
]
