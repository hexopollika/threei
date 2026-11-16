"""Archive invariants for informational stellar assessments."""
import numpy as np

from threei.processing.psf_models import assessment_t


def validate(value: assessment_t, radius: int):
    stability = value.stability
    if not np.isfinite(stability.limit) or not np.isclose(stability.limit, 13.276704135987622):
        raise ValueError('Invalid stability threshold')
    statistic = stability.distance2
    if ((statistic is None) != (stability.status == 'not assessed')
            or (statistic is not None and (not np.isfinite(statistic) or statistic < 0
                or radius == 20 or (statistic > stability.limit) != (stability.status == 'changed')))):
        raise ValueError('Invalid stability assessment')
    surroundings = value.surroundings
    if surroundings is None:
        return
    for array in (surroundings.science, surroundings.valid, surroundings.normalized_residual):
        if array.shape != (97, 97) or not np.all(np.isfinite(array)):
            raise ValueError('Invalid surroundings pixels')
    valid = surroundings.valid
    yy, xx = np.indices((97, 97))-48
    inside = np.maximum(abs(xx), abs(yy)) <= radius
    if (valid.dtype.kind != 'b' or not np.all(valid[inside])
            or not np.isclose(surroundings.valid_fraction, valid.mean())
            or surroundings.complete != bool(np.all(valid[~inside]))
            or not np.isfinite(surroundings.peak) or surroundings.peak < 0
            or not np.isclose(surroundings.peak, np.max(abs(surroundings.normalized_residual[valid])))
            or surroundings.outlier != (surroundings.peak > 8)
            or not 0 <= surroundings.tiles <= 144):
        raise ValueError('Invalid surroundings coverage or residual')
    maximum, threshold = surroundings.tile_max, surroundings.tile_limit
    if surroundings.tiles == 0:
        if maximum is not None or threshold is not None or surroundings.structured:
            raise ValueError('Unexpected background assessment')
    elif (maximum is None or threshold is None or not np.all(np.isfinite((maximum, threshold)))
            or maximum < 0 or threshold <= 0 or surroundings.structured != (maximum > threshold)):
        raise ValueError('Invalid background assessment')
