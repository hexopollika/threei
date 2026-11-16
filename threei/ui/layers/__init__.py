# Copyright (c) 2026 Sattarov T.N.
# Licensed under the MIT License
from __future__ import annotations

from importlib import import_module
from typing import TYPE_CHECKING, Any

_EXPORT_MODULES = {
    "image_layer_display_owner_t": "threei.ui.layers.image_layer_display_owner",
    "image_layer_geometry_t": "threei.ui.layers.image_layer_display_owner",
    "image_layer_update_result_t": "threei.ui.layers.image_layer_display_owner",
    "image_layer_adapter_t": "threei.ui.layers.layer_adapters",
    "layer_adapter_t": "threei.ui.layers.layer_adapters",
    "active_layer": "threei.ui.layers.napari_layer_guard",
    "napari_layer_insert_guard_t": "threei.ui.layers.napari_layer_guard",
    "points_layer_adapter_t": "threei.ui.layers.layer_adapters",
    "restore_active_layer": "threei.ui.layers.napari_layer_guard",
    "shapes_layer_adapter_t": "threei.ui.layers.layer_adapters",
}

__all__ = [
    "image_layer_display_owner_t",
    "image_layer_geometry_t",
    "image_layer_update_result_t",
    "image_layer_adapter_t",
    "layer_adapter_t",
    "active_layer",
    "napari_layer_insert_guard_t",
    "points_layer_adapter_t",
    "restore_active_layer",
    "shapes_layer_adapter_t",
]

if TYPE_CHECKING:
    from threei.ui.layers.image_layer_display_owner import (
        image_layer_display_owner_t,
        image_layer_geometry_t,
        image_layer_update_result_t,
    )
    from threei.ui.layers.layer_adapters import (
        image_layer_adapter_t,
        layer_adapter_t,
        points_layer_adapter_t,
        shapes_layer_adapter_t,
    )
    from threei.ui.layers.napari_layer_guard import (
        active_layer,
        napari_layer_insert_guard_t,
        restore_active_layer,
    )


def __getattr__(name: str) -> Any:
    module_name = _EXPORT_MODULES.get(name)
    if module_name is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    value = getattr(import_module(module_name), name)
    globals()[name] = value
    return value


def __dir__() -> list[str]:
    return sorted(set(globals()) | set(__all__))
