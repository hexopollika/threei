"""Portable PSF session schema, independent of layer identities and Qt objects."""
from dataclasses import dataclass

from threei.ui.psf.catalogue_task import result_t as catalogue_result_t
from threei.ui.psf.frame_state import settings_t
from threei.ui.psf.task import request_t, result_t


@dataclass(frozen=True, slots=True)
class frame_t:
    layer: str
    path: str
    hdu: int
    stamp: tuple[int, int] | None
    settings: settings_t
    request: request_t | None
    result: result_t | None
    catalogue: catalogue_result_t | None
    status: str


@dataclass(frozen=True, slots=True)
class snapshot_t:
    frames: tuple[frame_t, ...]
    checked: tuple[str, ...]
    current: str | None
    manual_checks: bool
    show_exclusion: bool
    show_stars: bool
