"""Full-cohort stationary kernels and descriptive support at the target."""
import numpy as np
from scipy.spatial import ConvexHull, QhullError

from threei.processing.frame_data import parameter_origin_t, sampled_psf_t
from threei.processing.reconstruction.models import anchor_t, fit_t, model_t, result_t, support_t
from threei.processing.reconstruction.render import evaluator_t


def support(positions: tuple[tuple[float, float], ...], target: tuple[float, float] | None) -> support_t:
    if target is None or len(positions) < 3:
        return support_t(positions, target, 'insufficient', None)
    points = np.asarray(positions)
    try:
        hull = ConvexHull(points)
    except QhullError:
        return support_t(positions, target, 'insufficient', None)
    location = np.asarray(target)
    if np.all(hull.equations[:, :2] @ location + hull.equations[:, 2] <= 1e-9):
        return support_t(positions, target, 'interpolation', 0.)
    vertices = points[hull.vertices]
    start, end = vertices, np.roll(vertices, -1, axis=0)
    segment = end-start
    fraction = np.clip(np.sum((location-start)*segment, axis=1)/np.sum(segment**2, axis=1), 0, 1)
    distance = float(np.min(np.linalg.norm(location-start-fraction[:, None]*segment, axis=1)))
    return support_t(positions, target, 'extrapolation', distance)


def create(fit: fit_t, anchors: tuple[anchor_t, ...], nominal_angle: float,
           target_xy: tuple[float, float] | None) -> model_t:
    image = evaluator_t((257, 257), nominal_angle)(np.array(fit.shape), np.array([0., 0., 0., 1., 0., 0.]), 0., fit.angle)
    small = image[64:193, 64:193].copy()
    energy129, energy257 = float(small.sum()), float(image.sum())
    if not np.all(np.isfinite(image) & (image >= 0)) or energy129 <= 0:
        raise ValueError('Invalid common stationary kernel')
    kernel = small/energy129
    kernel.setflags(write=False)
    positions = tuple(a.position_xy for a in anchors if a.position_xy is not None)
    return model_t(fit, kernel, energy129, energy257, support(positions, target_xy))


def assessment(result: result_t) -> str:
    model = result.common
    if model is None:
        return 'Full common model unavailable.'
    checks = [v for fold in result.folds if fold.section is None for v in fold.validation]
    evidence = model.support
    distance = '' if evidence.distance_px is None else f'; hull distance {evidence.distance_px:.2f} native px'
    motion = '' if result.motion is None else f'\nMotion: {result.motion.status}; {result.motion.description}'
    return (f'Experimental full common PSF; {len(model.fit.training)} anchors; sections '
            + ', '.join(f'S{s+1}' for s in result.sections)
            + f'. Heldout checks {sum(v.passed for v in checks)}/{len(checks)} (fold models, not full-model validation).'
            + f'\nSpatial support: {evidence.status}{distance}. Geometry is not target-PSF certification.'
            + f'\nUnnormalized energy: 129={model.energy129:.8g}; 257={model.energy257:.8g}.'
            + motion + '\n' + '\n'.join(result.notes))


def unavailability(result: result_t) -> str | None:
    """Existing numerical export gate, independent of scientific certification."""
    model = result.common
    if model is None or not model.fit.valid:
        return 'Full common PSF is numerically unavailable'
    common = [fold for fold in result.folds if fold.section is None]
    if {fold.fold for fold in common} != {0, 1} or not all(fold.fit.valid for fold in common):
        return 'Common PSF requires both numerically valid heldout folds'
    return None


def snapshot(result: result_t) -> sampled_psf_t:
    reason = unavailability(result)
    if reason is not None:
        raise ValueError(reason)
    model = result.common
    assert model is not None
    description = 'Full common stationary Moffat; all eligible anchors: '+', '.join(model.fit.training)
    return sampled_psf_t(model.kernel.copy(), parameter_origin_t('estimated', description), assessment(result))
