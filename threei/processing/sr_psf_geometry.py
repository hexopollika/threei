"""Section-aware source geometry for the experimental PSF operator."""
from typing import TYPE_CHECKING

import numpy as np
from astropy.wcs import WCS

if TYPE_CHECKING:
    from threei.processing.target_superres import SRFrame


def target_wcs(frame: 'SRFrame') -> WCS:
    geometry = frame.source_geometry
    if geometry is None:
        return frame.wcs.celestial
    if geometry.shape_yx != frame.sci_image.shape:
        raise ValueError('Source geometry differs from SCI shape')
    matches = [section for section in geometry.sections
               if section.bounds_xy[0]-.5 <= frame.x_center < section.bounds_xy[1]-.5
               and section.bounds_xy[2]-.5 <= frame.y_center < section.bounds_xy[3]-.5]
    if len(matches) != 1:
        raise ValueError('Target center must belong to exactly one WCS section')
    return matches[0].celestial_wcs()


def project(frame: 'SRFrame', reference: WCS, xy: tuple[np.ndarray, np.ndarray],
            target_yx: tuple[float, float], scale: int) -> tuple[np.ndarray, np.ndarray]:
    x, y = xy
    center = target_wcs(frame).pixel_to_world_values(frame.x_center, frame.y_center)
    cx, cy = reference.world_to_pixel_values(*center)
    if not np.all(np.isfinite((cx, cy))):
        raise ValueError('Invalid target WCS projection')
    if frame.source_geometry is None:
        sky = frame.wcs.celestial.pixel_to_world_values(x, y)
        rx, ry = reference.world_to_pixel_values(*sky)
    else:
        rx, ry = np.full(x.shape, np.nan), np.full(x.shape, np.nan)
        count = np.zeros(x.shape, dtype=np.uint16)
        for section in frame.source_geometry.sections:
            x0, x1, y0, y1 = section.bounds_xy
            inside = (x >= x0-.5) & (x < x1-.5) & (y >= y0-.5) & (y < y1-.5)
            if section.wcs_header is None or not np.any(inside):
                continue
            sky = section.celestial_wcs().pixel_to_world_values(x[inside], y[inside])
            rx[inside], ry[inside] = reference.world_to_pixel_values(*sky)
            count[inside] += 1
        rx[count != 1], ry[count != 1] = np.nan, np.nan
    return target_yx[1]+(rx-cx)*scale, target_yx[0]+(ry-cy)*scale
