# Copyright (c) 2026 Sattarov T.N.
# Licensed under the MIT License
from __future__ import annotations

from datetime import UTC, datetime
from io import BytesIO
import json
import os
from tempfile import NamedTemporaryFile
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

import numpy as np
from numpy.lib import format as np_format

from threei.app_metadata import APP_VERSION
from threei.ui.common.archive_stream import CHUNK_SIZE, array_size, payload_writer_t
from threei.operation import operation_control_t
from threei.ui.layer_bundle.models import bundle_payload_t, manifest_t


def write_bundle(
    path,
    *,
    data,
    layer: dict,
    controllers: dict[str, dict],
    control: operation_control_t | None = None,
) -> None:
    control = control or operation_control_t()
    control.report("Preparing layer bundle…")
    target = Path(path)
    array = np.asarray(data)
    controller_names = tuple(sorted(str(key) for key in controllers.keys()))
    manifest = manifest_t(
        app_version=APP_VERSION,
        created_utc=datetime.now(UTC).replace(microsecond=0).isoformat(),
        controllers=controller_names,
    )
    entries = {
        "manifest.json": _json_bytes(manifest.to_payload()),
        "layer.json": _json_bytes(layer),
    }
    for name in controller_names:
        control.check()
        entries[f"controllers/{name}.json"] = _json_bytes(controllers[name])
    total = array_size(array) + sum(len(raw) for raw in entries.values())
    temporary = None
    try:
        with NamedTemporaryFile(
            mode="w+b",
            dir=target.parent,
            prefix=f".{target.name}.",
            suffix=".tmp",
            delete=False,
        ) as stream:
            temporary = Path(stream.name)
            with ZipFile(stream, "w", compression=ZIP_DEFLATED) as archive:
                stage = "Writing image…"
                control.report(stage, 0, total)
                with archive.open("data.npy", "w", force_zip64=True) as outgoing:
                    writer = payload_writer_t(outgoing, control, stage, 0, total)
                    np_format.write_array(
                        writer, array, version=(2, 0), allow_pickle=False
                    )
                completed = writer.completed
                for member, raw in entries.items():
                    stage = "Writing layer settings…"
                    control.report(stage, completed, total)
                    with archive.open(member, "w", force_zip64=True) as outgoing:
                        writer = payload_writer_t(
                            outgoing, control, stage, completed, total
                        )
                        writer.write(raw)
                    completed = writer.completed
            control.report("Flushing archive…", completed, total)
            stream.flush()
            os.fsync(stream.fileno())
        control.begin_commit()
        os.replace(temporary, target)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def read_bundle(
    path, *, control: operation_control_t | None = None
) -> bundle_payload_t:
    control = control or operation_control_t()
    control.report("Reading layer bundle…")
    with ZipFile(Path(path), "r") as archive:
        if len(archive.namelist()) != len(set(archive.namelist())):
            raise ValueError("Duplicate entries in layer bundle")
        manifest = manifest_t.from_payload(
            _read_object(archive, "manifest.json", control)
        )
        if not manifest.is_supported():
            raise ValueError(
                f"unsupported layer bundle format: {manifest.format_id} schema {manifest.schema_version}"
            )
        members = {"manifest.json", manifest.layer_file, manifest.data_file}
        members.update(
            f"{manifest.controller_dir}/{name}.json" for name in manifest.controllers
        )
        try:
            total = sum(archive.getinfo(member).file_size for member in members)
        except KeyError as exc:
            raise ValueError(f"Layer bundle is missing an entry: {exc}") from exc
        control.report("Reading layer settings…", control.progress.completed, total)
        layer = _read_object(archive, manifest.layer_file, control)
        control.report("Reading image…", control.progress.completed, total)
        with _read_member(archive, manifest.data_file, control) as buffer:
            data = np.load(buffer, allow_pickle=False)
        control.check()
        if not isinstance(data, np.ndarray):
            raise ValueError("Layer bundle data must be a NumPy array")
        if "shape" in layer and tuple(layer["shape"]) != data.shape:
            raise ValueError("Layer bundle shape does not match its data")
        if "dtype" in layer and np.dtype(layer["dtype"]) != data.dtype:
            raise ValueError("Layer bundle dtype does not match its data")
        controllers = {}
        for name in manifest.controllers:
            control.report(
                "Reading overlay settings…", control.progress.completed, total
            )
            member = f"{manifest.controller_dir}/{name}.json"
            controllers[name] = _read_object(archive, member, control)
        control.check()
        return bundle_payload_t(manifest, layer, data, controllers)


def _read_member(archive, member, control):
    buffer = BytesIO()
    try:
        with archive.open(member) as incoming:
            while chunk := incoming.read(CHUNK_SIZE):
                control.check()
                buffer.write(chunk)
                progress = control.progress
                control.report(
                    progress.stage, progress.completed + len(chunk), progress.total
                )
        control.check()
        buffer.seek(0)
        return buffer
    except KeyError as exc:
        buffer.close()
        raise ValueError(f"Layer bundle is missing {member}") from exc
    except Exception:
        buffer.close()
        raise


def _read_object(archive: ZipFile, member: str, control: operation_control_t) -> dict:
    with _read_member(archive, member, control) as buffer:
        value = json.load(buffer)
    if not isinstance(value, dict):
        raise ValueError(f"Layer bundle {member} must contain an object")
    return value


def _json_bytes(payload: dict) -> bytes:
    return json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True).encode(
        "utf-8"
    )


__all__ = ["read_bundle", "write_bundle"]
