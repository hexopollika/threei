"""Normalized differential rates and explicit provenance of pixel motion."""
from dataclasses import dataclass, replace
from typing import Literal

import numpy as np
from astropy import units as u
from astropy.coordinates import FK5, TETE, SkyCoord, Longitude, Latitude
from astropy.time import Time
from astropy.wcs.utils import pixel_to_skycoord, skycoord_to_pixel

from threei.source_geometry import section_t


@dataclass(frozen=True, slots=True)
class rates_t:
    frame: Literal['FK5', 'APPT']
    ra_deg_per_second: float
    dec_deg_per_second: float
    origin: str
    equinox_jyear: float | None = None


@dataclass(frozen=True, slots=True)
class motion_t:
    stars_xy: tuple[float, float]
    status: Literal['confirmed', 'assumed', 'manual']
    description: str
    rates: rates_t | None = None
    epoch_utc: str | None = None
    exposure_seconds: float | None = None


def project(rates: rates_t, section: section_t, point_xy: tuple[float, float],
            epoch_utc: str, seconds: float, manual_equinox: float | None = None) -> motion_t:
    """Project the negative telescope displacement; RA rates are not cos(dec)-scaled."""
    if not np.all(np.isfinite((rates.ra_deg_per_second, rates.dec_deg_per_second, seconds))) or seconds <= 0:
        raise ValueError('Finite differential rates and positive exposure are required')
    status: Literal['confirmed', 'assumed', 'manual'] = 'confirmed'
    description = rates.origin
    if rates.frame == 'FK5':
        equinox = rates.equinox_jyear
        if manual_equinox is not None:
            equinox = manual_equinox
            status = 'manual'
            description += f'; manual differential-rate equinox J{equinox:g}'
        elif equinox is None:
            equinox = 2000.
            status = 'assumed'
            description += '; WARNING: differential-rate equinox unknown; J2000 assumed. Conditional reconstruction.'
        else:
            description += f'; confirmed differential-rate equinox J{equinox:g}'
        if not np.isfinite(equinox) or not 1800 <= equinox <= 2200:
            raise ValueError('Differential-rate equinox must be between J1800 and J2200')
        rates = replace(rates, equinox_jyear=float(equinox))
        reference = FK5(equinox=Time(equinox, format='jyear'))
    elif rates.frame == 'APPT':
        reference = TETE(obstime=Time(epoch_utc, scale='utc'))
        description += '; APPT at exposure midpoint (no equinox substitution)'
    else:
        raise ValueError('Unsupported differential-rate coordinate frame')
    wcs = section.celestial_wcs()
    base = pixel_to_skycoord(*point_xy, wcs, origin=0)
    center = base.transform_to(reference)
    half = np.array([-.5, .5])*seconds
    endpoints = SkyCoord(ra=Longitude(center.ra)+half*rates.ra_deg_per_second*u.deg,
                         dec=Latitude(center.dec)+half*rates.dec_deg_per_second*u.deg, frame=reference)
    x, y = skycoord_to_pixel(endpoints.transform_to(base.frame), wcs, origin=0)
    vector = (float(x[0]-x[1]), float(y[0]-y[1]))
    if not np.all(np.isfinite(vector)) or np.hypot(*vector) > 32:
        raise ValueError('Projected stellar displacement is unavailable or exceeds 32 px')
    return motion_t(vector, status, description, rates, epoch_utc, float(seconds))
