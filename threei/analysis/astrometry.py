"""Observation epochs and catalogue motion; no FITS or UI policy."""
from dataclasses import dataclass
import warnings

import numpy as np
from astropy.coordinates import SkyCoord
from astropy.time import Time
from astropy import units as u
from erfa import ErfaWarning

from threei.analysis.gaia import catalogue_t
from threei.operation import checkpoint


@dataclass(frozen=True, slots=True)
class epoch_t:
    utc_isot: str | None
    origin: str
    notes: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class coordinates_t:
    sky: SkyCoord
    source_indices: tuple[int, ...]
    notes: tuple[str, ...]


def propagate(catalogue: catalogue_t, epoch: epoch_t) -> coordinates_t:
    if epoch.utc_isot is None:
        raise ValueError("Observation epoch unavailable: " + "; ".join(epoch.notes))
    checkpoint("Propagating Gaia coordinates to observation epoch…")
    indices = tuple(i for i, source in enumerate(catalogue.sources)
                    if source.pmra is not None and source.pmdec is not None)
    notes = list(epoch.notes)
    notes.append(f"Epoch: {epoch.utc_isot} UTC ({epoch.origin}).")
    missing = len(catalogue.sources)-len(indices)
    if missing:
        notes.append(f"{missing} catalogue sources excluded: proper motion unknown.")
    if not indices:
        raise ValueError("No catalogue sources with known proper motion")
    sources = [catalogue.sources[i] for i in indices]
    original = SkyCoord(
        ra=np.array([s.ra_deg for s in sources])*u.deg,
        dec=np.array([s.dec_deg for s in sources])*u.deg,
        pm_ra_cosdec=np.array([s.pmra for s in sources], dtype=float)*u.mas/u.yr,
        pm_dec=np.array([s.pmdec for s in sources], dtype=float)*u.mas/u.yr,
        obstime=Time([s.ref_epoch for s in sources], format="jyear", scale="tcb"),
        frame="icrs",
    )
    with warnings.catch_warnings(record=True) as notices:
        warnings.simplefilter("always", ErfaWarning)
        sky = original.apply_space_motion(new_obstime=Time(epoch.utc_isot, scale="utc"))
    if notices:
        notes.append("Angular proper-motion propagation used without source distances.")
    notes.append("Parallax and perspective motion are not modelled; registration is diagnostic.")
    checkpoint()
    return coordinates_t(sky, indices, tuple(notes))
