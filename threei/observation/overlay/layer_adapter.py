# Copyright (c) 2026 Sattarov T.N.
# Licensed under the MIT License
from __future__ import annotations

from typing import Any, Protocol


class layer_metadata_adapter_protocol_t(Protocol):
    @property
    def is_valid(self) -> bool: ...

    @property
    def layer_key(self) -> str: ...

    def ensure_metadata(self) -> dict[str, Any]: ...

    def metadata_get(self, key: str, default: Any = None) -> Any: ...

    def metadata_set(self, key: str, value: Any) -> None: ...

    def metadata_pop(self, key: str, default: Any = None) -> Any: ...


class object_layer_metadata_adapter_t:
    """Metadata-only adapter for an external source-layer object."""

    def __init__(self, layer) -> None:
        self.layer = layer

    @property
    def is_valid(self) -> bool:
        return self.layer is not None and hasattr(self.layer, "metadata")

    @property
    def layer_key(self) -> str:
        return str(id(self.layer)) if self.is_valid else ""

    def ensure_metadata(self) -> dict[str, Any]:
        if not self.is_valid:
            return {}
        metadata = getattr(self.layer, "metadata", None)
        if isinstance(metadata, dict):
            return metadata
        metadata = {}
        try:
            self.layer.metadata = metadata
        except Exception:
            return {}
        return metadata

    def metadata_get(self, key: str, default: Any = None) -> Any:
        return self.ensure_metadata().get(key, default)

    def metadata_set(self, key: str, value: Any) -> None:
        if self.is_valid:
            self.ensure_metadata()[key] = value

    def metadata_pop(self, key: str, default: Any = None) -> Any:
        if not self.is_valid:
            return default
        return self.ensure_metadata().pop(key, default)


__all__ = [
    "layer_metadata_adapter_protocol_t",
    "object_layer_metadata_adapter_t",
]
