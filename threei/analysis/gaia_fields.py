"""Conservative consecutive field groups and explicit per-field catalogue views."""
from dataclasses import replace

import numpy as np
from astropy.coordinates import SkyCoord

from threei.analysis.gaia import catalogue_t, cone_t


def separation(left: cone_t, right: cone_t) -> float:
    return float(SkyCoord(left.ra_deg, left.dec_deg, unit='deg').separation(
        SkyCoord(right.ra_deg, right.dec_deg, unit='deg')).deg)


def cover(cones: tuple[cone_t, ...]) -> cone_t:
    if not cones:
        raise ValueError('No Gaia fields supplied')
    first = cones[0]
    radius = max(separation(first, cone)+cone.radius_deg for cone in cones)
    if len(cones) > 1:
        radius += 1e-9  # Cover the original cones despite query decimal rounding.
    result = cone_t(first.ra_deg, first.dec_deg, radius)
    result.query()
    return result


def group(cones: tuple[cone_t, ...]) -> tuple[tuple[int, ...], ...]:
    groups: list[tuple[int, ...]] = []
    for index, cone in enumerate(cones):
        cone.query()
        if groups:
            previous = tuple(cones[i] for i in groups[-1])
            # Avoid joining disjoint fields merely because their enclosing cone grew.
            overlaps = any(separation(other, cone) <= other.radius_deg+cone.radius_deg
                           for other in previous)
            try:
                if overlaps:
                    cover((*previous, cone))
                    groups[-1] += (index,)
                    continue
            except ValueError:
                pass  # Keep the existing 1-degree server acquisition bound.
        groups.append((index,))
    return tuple(groups)


def select(catalogue: catalogue_t, cone: cone_t) -> catalogue_t:
    query = cone.query()
    if catalogue.query == query:
        return catalogue
    # Selection must use the same coordinates/radius rounded into the original ADQL.
    ra, dec, radius = (float(f'{value:.10f}') for value in
                       (cone.ra_deg, cone.dec_deg, cone.radius_deg))
    if catalogue.sources:
        coordinates = SkyCoord([s.ra_deg for s in catalogue.sources],
                               [s.dec_deg for s in catalogue.sources], unit='deg')
        inside = np.asarray(SkyCoord(ra, dec, unit='deg').separation(coordinates).deg) <= radius
        sources = tuple(s for s, keep in zip(catalogue.sources, inside) if keep)
    else:
        sources = ()
    provenance = catalogue.query+'\n-- Local field selection: '+query
    return replace(catalogue, sources=sources, query=provenance)
