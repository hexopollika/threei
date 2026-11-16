"""Shared orbital geometry and observing projections; the coma is schematic, never fitted."""
from __future__ import annotations

from dataclasses import dataclass
import numpy as np
from numpy.typing import ArrayLike


@dataclass(frozen=True, slots=True)
class geometry_t:
    # Coordinates in the current viewing basis; trajectory offsets in AU.
    sun: tuple[float, float, float]
    tangent: tuple[float, float, float]
    normal: tuple[float, float, float]
    trajectory: tuple[tuple[float, float, float], ...]
    epoch_utc: str
    # Rows map ICRF to the viewing basis (east/north/telescope for source data).
    icrf_basis: tuple[tuple[float, float, float], ...] | None = None


def telescope_geometry(positions: ArrayLike, velocity: ArrayLike, ra_deg: float, dec_deg: float, epoch_utc: str) -> geometry_t:
    positions = np.asarray(positions, dtype=float)
    velocity = np.asarray(velocity, dtype=float)
    if positions.ndim != 2 or positions.shape[1] != 3 or len(positions) < 3 or len(positions) % 2 != 1:
        raise ValueError("Trajectory needs an odd number of 3D positions")
    if not np.all(np.isfinite(positions)) or velocity.shape != (3,) or not np.all(np.isfinite(velocity)):
        raise ValueError("Invalid orbital vectors")
    if not np.isfinite(ra_deg) or not np.isfinite(dec_deg) or abs(dec_deg) > 90:
        raise ValueError("Invalid telescope line of sight")
    ra, dec = np.radians([ra_deg, dec_deg])
    basis = np.array([
        [-np.sin(ra), np.cos(ra), 0],
        [-np.sin(dec) * np.cos(ra), -np.sin(dec) * np.sin(ra), np.cos(dec)],
        [-np.cos(dec) * np.cos(ra), -np.cos(dec) * np.sin(ra), -np.sin(dec)],
    ])
    center = positions[len(positions) // 2]
    sun = _unit(-center) @ basis.T
    tangent = _unit(velocity) @ basis.T
    normal = _unit(np.cross(center, velocity)) @ basis.T
    relative = (positions - center) @ basis.T
    return geometry_t(tuple(sun), tuple(tangent), tuple(normal), tuple(map(tuple, relative)), epoch_utc, tuple(map(tuple, basis)))


def _unit(value: np.ndarray) -> np.ndarray:
    length = float(np.linalg.norm(value))
    if not np.isfinite(length) or length <= 1e-15:
        raise ValueError("Degenerate orbital geometry")
    return value / length


@dataclass(frozen=True, slots=True)
class side_view_t:
    geometry: geometry_t
    telescope: tuple[float, float, float]


def side_geometry(geometry: geometry_t) -> side_view_t:
    """Quarter-turn about shared horizontal: (east, north, observer) -> (east, -observer, north)."""
    rotation = np.array([[1., 0., 0.], [0., 0., -1.], [0., 1., 0.]])
    sun, tangent, normal = np.asarray([geometry.sun, geometry.tangent, geometry.normal]) @ rotation.T
    trajectory = np.asarray(geometry.trajectory) @ rotation.T
    basis = None if geometry.icrf_basis is None else tuple(map(tuple, rotation @ np.asarray(geometry.icrf_basis)))
    return side_view_t(
        geometry_t(tuple(sun), tuple(tangent), tuple(normal), tuple(map(tuple, trajectory)),
                   geometry.epoch_utc, basis),
        (0., -1., 0.),
    )
