"""Read the selected source geometry before acquiring its Gaia field."""
from contextlib import nullcontext, AbstractContextManager
from typing import cast
from dataclasses import dataclass
from pathlib import Path

from threei.analysis.gaia import client_t, result_t as catalogue_result_t, field_cone, cone_t
from threei.operation import checkpoint
from threei.source_geometry import geometry_t, from_payload
from threei.ui.super_resolution.task_runner import import_napari_fits_hdu


@dataclass(frozen=True, slots=True)
class request_t:
    path: str
    hdu_index: int
    refresh: bool = False


@dataclass(frozen=True, slots=True)
class result_t:
    catalogue: catalogue_result_t
    geometry: geometry_t
    source_stamp: tuple[int, int] | None = None


@dataclass(frozen=True, slots=True)
class field_t:
    request: request_t
    geometry: geometry_t
    cone: cone_t
    source_stamp: tuple[int, int]


def inspect(request: request_t) -> field_t:
    checkpoint("Reading source geometry…")
    plugin = import_napari_fits_hdu()
    if plugin is None:
        raise RuntimeError("FITS reader unavailable")
    path = Path(request.path)
    before = path.stat()
    operation_scope = getattr(plugin, "operation_scope", None)
    scope = cast(AbstractContextManager, operation_scope(checkpoint)) if callable(operation_scope) else nullcontext()
    with scope:
        context = plugin.load_fits_context(path=request.path, hdu_index=request.hdu_index,
                                           load_arrays=False)
    geometry = from_payload(getattr(context, "source_geometry", None))
    if geometry is None:
        raise ValueError("Source section geometry unavailable; update the FITS reader")
    cone = field_cone(geometry)
    after = path.stat()
    if (before.st_mtime_ns, before.st_size) != (after.st_mtime_ns, after.st_size):
        raise ValueError("Source FITS changed during catalogue acquisition; load again")
    checkpoint()
    return field_t(request, geometry, cone, (after.st_mtime_ns, after.st_size))


def bind(field: field_t, catalogue: catalogue_result_t) -> result_t:
    stamp = Path(field.request.path).stat()
    if field.source_stamp != (stamp.st_mtime_ns, stamp.st_size):
        raise ValueError("Source FITS changed during catalogue acquisition; load again")
    checkpoint()
    return result_t(catalogue, field.geometry, field.source_stamp)


def run(request: request_t, client: client_t) -> result_t:
    field = inspect(request)
    return bind(field, client.load(field.cone, refresh=request.refresh))
