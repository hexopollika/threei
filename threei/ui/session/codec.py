"""Portable archives: streamed payloads, cooperative cancellation and atomic commit."""

from __future__ import annotations

from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile
from zipfile import ZipFile, ZIP_DEFLATED
from typing import TypedDict

import numpy as np
from numpy.lib import format as np_format

from threei.app_metadata import APP_VERSION
from threei.ui.common.archive_stream import CHUNK_SIZE, payload_writer_t, array_size
from threei.operation import operation_control_t
from threei.ui.session import diagnostic_assets


class manifest_t(TypedDict):
    format: str
    schema: int
    app_version: str
    state: dict
    files: dict[str, str]


FORMAT = "threei.session"
SCHEMA = 2


def write_session(
    path,
    state: dict,
    arrays: dict,
    sources: dict,
    *,
    control: operation_control_t | None = None,
) -> None:
    control = control or operation_control_t()
    control.report("Preparing archive…")
    portable_state, diagnostics = diagnostic_assets.pack(state, control)
    target = Path(path)
    temporary = None
    total = sum(array_size(np.asarray(array)) for array in arrays.values())
    total += sum(array_size(array) for array in diagnostics.values())
    total += sum(Path(source).stat().st_size for source in sources.values())
    completed = 0
    try:
        with NamedTemporaryFile(
            dir=target.parent, prefix=f".{target.name}.", suffix=".tmp", delete=False
        ) as stream:
            temporary = Path(stream.name)
            files = {}
            with ZipFile(stream, "w", compression=ZIP_DEFLATED) as archive:
                payloads = [(f'arrays/{key}.npy', array) for key, array in arrays.items()]
                payloads.extend((f'diagnostics/{key}.npy', array) for key, array in diagnostics.items())
                for index, (member, array) in enumerate(payloads, 1):
                    stage = f"Writing arrays: {index} of {len(payloads)}"
                    control.report(stage, completed, total)
                    with archive.open(member, "w", force_zip64=True) as outgoing:
                        writer = payload_writer_t(
                            outgoing, control, stage, completed, total
                        )
                        np_format.write_array(
                            writer,
                            np.asarray(array),
                            version=(2, 0),
                            allow_pickle=False,
                        )
                    completed = writer.completed
                    files[member] = writer.digest.hexdigest()
                for index, (key, source) in enumerate(sources.items(), 1):
                    stage = f"Writing FITS: {index} of {len(sources)}"
                    control.report(stage, completed, total)
                    source = Path(source)
                    before = source.stat()
                    expected_stamp = state.get("source_stamps", {}).get(key)
                    if expected_stamp is not None and tuple(expected_stamp) != (before.st_mtime_ns, before.st_size):
                        raise ValueError(f"Source changed after session capture: {source}")
                    member = f"sources/{key}.fits"
                    with (
                        source.open("rb") as incoming,
                        archive.open(member, "w", force_zip64=True) as outgoing,
                    ):
                        writer = payload_writer_t(
                            outgoing, control, stage, completed, total
                        )
                        while chunk := incoming.read(CHUNK_SIZE):
                            writer.write(chunk)
                    after = source.stat()
                    if (before.st_size, before.st_mtime_ns) != (
                        after.st_size,
                        after.st_mtime_ns,
                    ):
                        raise ValueError(f"Source changed during save: {source}")
                    completed = writer.completed
                    files[member] = writer.digest.hexdigest()
                control.report("Writing session metadata…", completed, total)
                manifest: manifest_t = {
                    "format": FORMAT,
                    "schema": SCHEMA,
                    "app_version": APP_VERSION,
                    # File mtimes guard this save operation, not portable identity.
                    "state": {key: value for key, value in portable_state.items() if key != "source_stamps"},
                    "files": files,
                }
                archive.writestr(
                    "session.json",
                    json.dumps(manifest, ensure_ascii=False, allow_nan=False),
                )
            control.report("Flushing archive…", completed, total)
            stream.flush()
            os.fsync(stream.fileno())
        control.begin_commit()
        os.replace(temporary, target)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def read_session(
    path, asset_directory, *, control: operation_control_t | None = None
) -> tuple[manifest_t, dict[str, np.ndarray], dict[str, str]]:
    """Validate before constructing a viewer; never extract archive-provided paths."""
    control = control or operation_control_t()
    control.report("Reading session metadata…")
    arrays, sources, diagnostics = {}, {}, {}
    created = []
    try:
        with ZipFile(path) as archive:
            names = archive.namelist()
            if len(names) != len(set(names)):
                raise ValueError("Duplicate session archive entries")
            manifest = json.loads(archive.read("session.json"))
            if manifest.get("format") != FORMAT or manifest.get("schema") not in (1, SCHEMA):
                raise ValueError("Unsupported session format/version")
            if not isinstance(manifest.get("state"), dict) or not isinstance(
                manifest.get("files"), dict
            ):
                raise ValueError("Invalid session manifest")
            if set(names) != {"session.json", *manifest["files"]}:
                raise ValueError("Session archive entries do not match the manifest")
            total = sum(
                archive.getinfo(member).file_size for member in manifest["files"]
            )
            completed = 0
            counts = {
                kind: sum(member.startswith(kind + "/") for member in manifest["files"])
                for kind in ("arrays", "sources", "diagnostics")
            }
            seen = {kind: 0 for kind in counts}
            allowed = {"arrays", "sources", "diagnostics"} if manifest['schema'] == SCHEMA else {"arrays", "sources"}
            for member, checksum in manifest["files"].items():
                pieces = member.split("/")
                if len(pieces) != 2 or pieces[0] not in allowed:
                    raise ValueError("Invalid session member")
                key, suffix = os.path.splitext(pieces[1])
                if not key or any(c not in "0123456789abcdef-" for c in key):
                    raise ValueError("Invalid session asset ID")
                is_array = pieces[0] in {"arrays", "diagnostics"} and suffix == ".npy"
                is_source = pieces[0] == "sources" and suffix == ".fits"
                if not (is_array or is_source):
                    raise ValueError("Invalid session asset type")
                kind = pieces[0]
                seen[kind] += 1
                label = {'arrays': 'images', 'diagnostics': 'diagnostics', 'sources': 'FITS'}[kind]
                stage = f"Reading {label}: {seen[kind]} of {counts[kind]}"
                control.report(stage, completed, total)
                if is_array:
                    destination = None
                    sink = BytesIO()
                else:
                    destination = Path(asset_directory) / f"{key}.fits"
                    sink = destination.open("wb")
                    created.append(destination)
                with sink, archive.open(member) as incoming:
                    digest = sha256()
                    while chunk := incoming.read(CHUNK_SIZE):
                        control.check()
                        digest.update(chunk)
                        sink.write(chunk)
                        completed += len(chunk)
                        control.report(stage, completed, total)
                    if digest.hexdigest() != checksum:
                        raise ValueError(f"Session checksum mismatch: {member}")
                    if is_array:
                        control.check()
                        sink.seek(0)
                        array = np.load(sink, allow_pickle=False)
                        if not isinstance(array, np.ndarray):
                            raise ValueError("Invalid session array")
                        destination_arrays = diagnostics if kind == 'diagnostics' else arrays
                        destination_arrays[key] = array
                    else:
                        sources[key] = str(destination)
            control.check()
        manifest['state'] = diagnostic_assets.unpack(manifest['state'], diagnostics, control,
                                                     binary=manifest['schema'] == SCHEMA)
        return manifest, arrays, sources
    except Exception:
        for destination in created:
            destination.unlink(missing_ok=True)
        raise
