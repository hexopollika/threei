"""Instrument-independent celestial geometry for sections of an input image."""
from dataclasses import dataclass
from collections.abc import Mapping
import warnings

import numpy as np
from astropy.coordinates import SkyCoord, ICRS
from typing import cast
from astropy.io import fits
from astropy.wcs import WCS, FITSFixedWarning
from astropy.wcs.utils import pixel_to_skycoord, skycoord_to_pixel


@dataclass(frozen=True, slots=True)
class section_t:
    bounds_xy: tuple[int, int, int, int]
    wcs_header: str | None
    source_hdu: int
    reason: str = ""

    def celestial_wcs(self) -> WCS:
        if self.wcs_header is None:
            raise ValueError(self.reason or "Section has no celestial WCS")
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", category=FITSFixedWarning)
            wcs = WCS(fits.Header.fromstring(self.wcs_header)).celestial
        if not wcs.has_celestial:
            raise ValueError("Section has no celestial WCS")
        return wcs


@dataclass(frozen=True, slots=True)
class projection_t:
    section_index: int
    source_indices: np.ndarray
    xy: np.ndarray


@dataclass(frozen=True, slots=True)
class geometry_t:
    shape_yx: tuple[int, int]
    sections: tuple[section_t, ...]
    accuracy: str = "header_unverified"

    def footprint(self) -> SkyCoord:
        """Sample every section boundary; RA wrap handled in celestial space."""
        samples = []
        for section in self.sections:
            x0, x1, y0, y1 = section.bounds_xy
            x = np.linspace(x0-.5, x1-.5, 9)
            y = np.linspace(y0-.5, y1-.5, 9)
            xx = np.concatenate([x, x, np.full(9, x0-.5), np.full(9, x1-.5)])
            yy = np.concatenate([np.full(9, y0-.5), np.full(9, y1-.5), y, y])
            sky = cast(ICRS, pixel_to_skycoord(xx, yy, section.celestial_wcs(), origin=0).transform_to(ICRS()).frame)
            samples.append(np.column_stack([sky.ra.deg, sky.dec.deg]))
        if not samples:
            raise ValueError("Source geometry has no sections")
        coordinates = np.concatenate(samples)
        if not np.all(np.isfinite(coordinates)):
            raise ValueError("Nonfinite source footprint")
        return SkyCoord(coordinates[:, 0], coordinates[:, 1], unit="deg", frame="icrs")

    def project(self, sky: SkyCoord) -> tuple[projection_t, ...]:
        """Preserve separate projections at overlaps; never silently deduplicate."""
        projected = []
        for index, section in enumerate(self.sections):
            xy = np.column_stack(skycoord_to_pixel(sky, section.celestial_wcs(), origin=0))
            x0, x1, y0, y1 = section.bounds_xy
            inside = (np.all(np.isfinite(xy), axis=1) & (xy[:, 0] >= x0-.5)
                      & (xy[:, 0] < x1-.5) & (xy[:, 1] >= y0-.5) & (xy[:, 1] < y1-.5))
            indices = np.flatnonzero(inside)
            selected = xy[inside].copy()
            indices.setflags(write=False)
            selected.setflags(write=False)
            projected.append(projection_t(index, indices, selected))
        return tuple(projected)


def from_payload(payload: object) -> geometry_t | None:
    """Decode the reader boundary; unknown legacy geometry stays unknown."""
    if payload is None:
        return None
    if not isinstance(payload, Mapping) or payload.get("version") != 1:
        raise ValueError("Unsupported source geometry")
    shape = payload.get("shape_yx")
    if (not isinstance(shape, (list, tuple)) or len(shape) != 2
            or any(type(value) is not int or value <= 0 for value in shape)):
        raise ValueError("Invalid source geometry shape")
    raw_sections = payload.get("sections")
    if not isinstance(raw_sections, (list, tuple)) or not raw_sections:
        raise ValueError("Source geometry has no sections")
    sections = []
    for raw in raw_sections:
        if not isinstance(raw, Mapping):
            raise ValueError("Invalid geometry section")
        bounds = raw.get("bounds_xy")
        if (not isinstance(bounds, (list, tuple)) or len(bounds) != 4
                or any(type(value) is not int for value in bounds)):
            raise ValueError("Invalid geometry section bounds")
        x0, x1, y0, y1 = bounds
        if not (0 <= x0 < x1 <= shape[1] and 0 <= y0 < y1 <= shape[0]):
            raise ValueError("Geometry section outside source array")
        header = raw.get("wcs_header")
        if header is not None and not isinstance(header, str):
            raise ValueError("Invalid section WCS")
        hdu = raw.get("source_hdu")
        if type(hdu) is not int or hdu < 0:
            raise ValueError("Invalid section source HDU")
        sections.append(section_t((x0, x1, y0, y1), header, hdu, str(raw.get("reason", ""))))
    return geometry_t((shape[0], shape[1]), tuple(sections), str(payload.get("accuracy", "unknown")))
