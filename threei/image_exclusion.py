"""Immutable exclusion geometry shared by scientific source consumers."""
from dataclasses import dataclass, asdict
import numpy as np
from threei.operation import checkpoint


@dataclass(frozen=True, slots=True)
class ellipse_t:
    center_yx: tuple[float, float]
    radius_yx: tuple[float, float]
    angle_deg: float = 0.


@dataclass(frozen=True, slots=True)
class snapshot_t:
    shape: tuple[int, int]
    ellipses: tuple[ellipse_t, ...] = ()

    def validate(self) -> None:
        if len(self.shape) != 2 or any(type(v) is not int or v <= 0 for v in self.shape):
            raise ValueError('Invalid image mask source shape')
        for ellipse in self.ellipses:
            if (len(ellipse.center_yx) != 2 or len(ellipse.radius_yx) != 2
                    or not np.isfinite((*ellipse.center_yx, *ellipse.radius_yx, ellipse.angle_deg)).all()
                    or min(ellipse.radius_yx) <= 0):
                raise ValueError('Invalid image mask ellipse')

    def rasterize(self, shape: tuple[int, int]) -> np.ndarray:
        self.validate()
        if tuple(shape) != self.shape:
            raise ValueError('Image masks differ from source SCI shape')
        excluded = np.zeros(shape, dtype=bool)
        # Work only inside each ellipse bounding box; no full-frame grids per mask.
        for ellipse in self.ellipses:
            checkpoint('Applying image masks…')
            cy, cx = ellipse.center_yx
            ry, rx = ellipse.radius_yx
            angle = np.radians(ellipse.angle_deg)
            ca, sa = np.cos(angle), np.sin(angle)
            hx = np.hypot(rx*ca, ry*sa)
            hy = np.hypot(rx*sa, ry*ca)
            y0, y1 = max(0, int(np.ceil(cy-hy))), min(shape[0], int(np.floor(cy+hy))+1)
            x0, x1 = max(0, int(np.ceil(cx-hx))), min(shape[1], int(np.floor(cx+hx))+1)
            if y1 <= y0 or x1 <= x0:
                continue
            yy, xx = np.ogrid[y0:y1, x0:x1]
            dx, dy = xx-cx, yy-cy
            excluded[y0:y1, x0:x1] |= ((dx*ca+dy*sa)/rx)**2 + ((-dx*sa+dy*ca)/ry)**2 <= 1.
        return excluded

    def to_payload(self) -> dict:
        self.validate()
        return asdict(self)


def from_payload(payload: dict) -> snapshot_t:
    if not isinstance(payload, dict) or set(payload) != {'shape', 'ellipses'}:
        raise ValueError('Invalid image mask snapshot')
    values = []
    for raw in payload['ellipses']:
        if not isinstance(raw, dict) or set(raw) != {'center_yx', 'radius_yx', 'angle_deg'}:
            raise ValueError('Invalid image mask geometry')
        values.append(ellipse_t(tuple(raw['center_yx']), tuple(raw['radius_yx']), raw['angle_deg']))
    result = snapshot_t(tuple(payload['shape']), tuple(values))
    result.validate()
    return result


def apply_weight(weight: np.ndarray | None, excluded: np.ndarray) -> np.ndarray | None:
    """Never mutate cached ERR/DQ weights, and retain uniform weights if nothing is excluded."""
    if not np.any(excluded):
        return weight
    result = np.ones(excluded.shape, dtype=float) if weight is None else np.array(weight, dtype=float, copy=True)
    if result.shape != excluded.shape:
        raise ValueError('Image masks differ from weight shape')
    result[excluded] = 0.
    return result
