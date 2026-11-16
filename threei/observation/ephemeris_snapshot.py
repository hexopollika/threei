"""Portable ephemeris cache for saved observations; bound to target, epoch and site."""
from __future__ import annotations

from dataclasses import asdict
import numpy as np
from threei.observation.geometry import geometry_t
from threei.observation.target_ephemeris_contract import target_ephemeris_request_t, target_ephemeris_result_t
from threei.observation.target_ephemeris_observer_policy import _ephemeris_cache_key_builder_t

METADATA_KEY = "observation_ephemeris_snapshot"


def _key(request: target_ephemeris_request_t) -> dict:
    key = asdict(_ephemeris_cache_key_builder_t().build(request))
    # File location/HDU are not astronomical identity and may change in archives.
    key.pop("fits_path")
    key.pop("hdu_index")
    return key


def snapshot(request: target_ephemeris_request_t, result: target_ephemeris_result_t) -> dict | None:
    if result.geometry is None or result.status != "ok":
        return None
    return {"version": 1, "key": _key(request), "result": asdict(result)}


def restore(request: target_ephemeris_request_t, payload: object) -> target_ephemeris_result_t | None:
    if not isinstance(payload, dict) or payload.get("version") != 1 or payload.get("key") != _key(request):
        return None
    try:
        value = dict(payload["result"])
        raw = value.pop("geometry")
        basis_raw = raw.get("icrf_basis")
        basis = tuple(map(_vector, basis_raw)) if basis_raw is not None else None
        if basis is not None:
            matrix = np.asarray(basis)
            if matrix.shape != (3, 3) or not np.all(np.isfinite(matrix)):
                return None
            if not np.allclose(matrix @ matrix.T, np.eye(3), atol=1e-8) or not np.isclose(np.linalg.det(matrix), -1):
                return None
        geometry = geometry_t(
            _vector(raw["sun"]), _vector(raw["tangent"]), _vector(raw["normal"]),
            tuple(map(_vector, raw["trajectory"])), str(raw["epoch_utc"]), basis,
        )
        axes = np.asarray([geometry.sun, geometry.tangent, geometry.normal], dtype=float)
        trajectory = np.asarray(geometry.trajectory, dtype=float)
        if axes.shape != (3, 3) or not np.all(np.isfinite(axes)):
            return None
        if not np.allclose(np.linalg.norm(axes, axis=1), 1) or abs(np.dot(axes[1], axes[2])) > 1e-6:
            return None
        if trajectory.shape != (17, 3) or not np.all(np.isfinite(trajectory)) or not np.allclose(trajectory[8], 0):
            return None
        for name in ("target_distance_au", "target_heliocentric_distance_au", "sun_pa_deg", "earth_pa_deg"):
            if value.get(name) is not None and not np.isfinite(float(value[name])):
                return None
        for name in ("attempted_target_names", "failed_observer_attempts"):
            value[name] = tuple(value[name])
        value["timings_ms"] = ()
        value["source"] = "archive_ephemeris"
        result = target_ephemeris_result_t(geometry=geometry, **value)
        return result if result.status == "ok" else None
    except (KeyError, TypeError, ValueError):
        return None


def _vector(value) -> tuple[float, float, float]:
    x, y, z = value
    return float(x), float(y), float(z)
