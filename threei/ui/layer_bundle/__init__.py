# Copyright (c) 2026 Sattarov T.N.
# Licensed under the MIT License
from __future__ import annotations

from importlib import import_module
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from threei.ui.layer_bundle.controller import layer_bundle_controller_t


def setup_layer_bundle(viewer):
    from threei.ui.layer_bundle.controller import layer_bundle_controller_t

    return layer_bundle_controller_t.setup(viewer)


__all__ = [
    "layer_bundle_controller_t",
    "setup_layer_bundle",
]


def __getattr__(name: str) -> Any:
    if name != "layer_bundle_controller_t":
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    value = getattr(
        import_module("threei.ui.layer_bundle.controller"),
        "layer_bundle_controller_t",
    )
    globals()[name] = value
    return value


def __dir__() -> list[str]:
    return sorted(set(globals()) | set(__all__))
