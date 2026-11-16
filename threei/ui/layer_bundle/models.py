# Copyright (c) 2026 Sattarov T.N.
# Licensed under the MIT License
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


FORMAT_ID = "threei.layer_bundle.v1"
SCHEMA_VERSION = 1


@dataclass(slots=True, frozen=True)
class manifest_t:
    format_id: str = FORMAT_ID
    schema_version: int = SCHEMA_VERSION
    app_version: str = ""
    created_utc: str = ""
    layer_file: str = "layer.json"
    data_file: str = "data.npy"
    controller_dir: str = "controllers"
    controllers: tuple[str, ...] = ()

    def to_payload(self) -> dict[str, Any]:
        return {
            "format_id": str(self.format_id),
            "schema_version": int(self.schema_version),
            "app_version": str(self.app_version),
            "created_utc": str(self.created_utc),
            "layer_file": str(self.layer_file),
            "data_file": str(self.data_file),
            "controller_dir": str(self.controller_dir),
            "controllers": list(self.controllers),
        }

    @classmethod
    def from_payload(cls, payload: dict[str, Any]):
        controllers = payload.get("controllers", ())
        if (not isinstance(controllers, (tuple, list))
                or any(not isinstance(name, str) or not name or "/" in name or "\\" in name
                       for name in controllers)
                or len(set(controllers)) != len(controllers)):
            raise ValueError("Invalid layer bundle controller list")
        return cls(
            format_id=str(payload.get("format_id", "")),
            schema_version=int(payload.get("schema_version", 0)),
            app_version=str(payload.get("app_version", "")),
            created_utc=str(payload.get("created_utc", "")),
            layer_file=str(payload.get("layer_file", "layer.json")),
            data_file=str(payload.get("data_file", "data.npy")),
            controller_dir=str(payload.get("controller_dir", "controllers")),
            controllers=tuple(str(item) for item in controllers if str(item)),
        )

    def is_supported(self) -> bool:
        return (
            str(self.format_id) == FORMAT_ID
            and int(self.schema_version) == SCHEMA_VERSION
        )


@dataclass(slots=True, frozen=True)
class bundle_payload_t:
    manifest: manifest_t
    layer: dict[str, Any]
    data: object
    controllers: dict[str, dict[str, Any]] = field(default_factory=dict)


__all__ = [
    "FORMAT_ID",
    "SCHEMA_VERSION",
    "bundle_payload_t",
    "manifest_t",
]
