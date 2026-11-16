"""Horizons ICRF vectors at target emission time, projected from the observing site."""
from __future__ import annotations

from typing import Any, cast
import numpy as np
from astropy.time import Time
from threei.observation.geometry import geometry_t, telescope_geometry


def query_geometry(horizons_factory: Any, target_name: str, id_type: str | None,
                   obstime: Time, row: Any) -> geometry_t:
    # Observer-table RA/DEC are astrometric ICRF, already corrected for down-leg
    # light time. Vector-table epochs are TDB and must refer to emission time.
    ra, dec, light_minutes = (float(row[key]) for key in ('RA', 'DEC', 'lighttime'))
    if not np.all(np.isfinite([ra, dec, light_minutes])) or light_minutes < 0:
        raise ValueError("Missing astrometric sightline/light time")
    epoch = float(cast(Any, obstime.tdb).jd) - light_minutes / 1440.0
    offsets = np.linspace(-0.5, 0.5, 17)
    query = horizons_factory(id=target_name, location='500@10', epochs=list(epoch + offsets), id_type=id_type)
    table = query.vectors(refplane='earth', aberrations='geometric')
    if len(table) != len(offsets):
        raise ValueError("Incomplete orbital arc")
    if any(np.any(np.ma.getmaskarray(table[key])) for key in ("x", "y", "z", "vx", "vy", "vz")):
        raise ValueError("Masked orbital samples")
    positions = np.column_stack([np.asarray(table[key], dtype=float) for key in ('x', 'y', 'z')])
    center = table[len(offsets) // 2]
    velocity = np.array([float(center[key]) for key in ('vx', 'vy', 'vz')])
    return telescope_geometry(positions, velocity, ra, dec, str(cast(Any, obstime.utc).isot))
