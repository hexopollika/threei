# Copyright (c) 2026 Sattarov T.N.
# Licensed under the MIT License
from __future__ import annotations

from typing import Protocol, runtime_checkable


@runtime_checkable
class state_contributor_t(Protocol):
    def layer_bundle_snapshot_for_layer(self, layer) -> dict | None:
        ...

    def restore_layer_bundle_snapshot(self, layer, payload: dict) -> None:
        ...


__all__ = [
    "state_contributor_t",
]
