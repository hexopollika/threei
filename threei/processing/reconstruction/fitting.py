"""Training-only initializers; fixed-shape heldout validation without clipping."""
import numpy as np
from scipy.optimize import least_squares, OptimizeResult
from typing import Literal
from scipy.sparse import block_diag, csr_matrix, hstack, vstack

from threei.operation import checkpoint
from threei.processing.reconstruction.models import anchor_t, fit_t, validation_t, search_t, search_candidate_t
from threei.processing.reconstruction.render import evaluator_t


def _valid(fit) -> bool:
    jac = fit.jac.toarray() if hasattr(fit.jac, 'toarray') else fit.jac
    singular = np.linalg.svd(jac/np.maximum(np.linalg.norm(jac, axis=0), 1e-30), compute_uv=False)
    return bool(fit.success and not fit.active_mask.any() and singular[-1] > singular[0]*1e-8)


def _canonical_shape(parameters: np.ndarray) -> tuple[float, ...]:
    """Label components after fitting, without imposing a boundary on the search."""
    shape = parameters.copy()
    if shape[4] < 0 or (shape[4] == 0 and shape[5] < 0):
        shape[4:6] *= -1
        shape[6] = 1-shape[6]
    return tuple(float(v) for v in shape)


def _nuisance(anchor: anchor_t) -> np.ndarray:
    radius = (anchor.science.shape[0]-1)//2
    yy, xx = np.indices(anchor.science.shape, dtype=float)-radius
    design = np.stack([np.ones_like(xx), xx, yy], axis=-1)
    border = np.maximum(abs(xx), abs(yy)) >= radius-3
    sky = np.linalg.lstsq(design[border], anchor.science[border], rcond=None)[0]
    flux = max(float(np.maximum(anchor.science-design@sky, 0).sum()), 1.)
    return np.r_[sky, flux, 0., 0.]


def _solve(anchors: tuple[anchor_t, ...], starts: list[np.ndarray], length: float, angle: float,
           count: int, refine: bool = False) -> list[OptimizeResult]:
    evaluators = [evaluator_t(a.science.shape, angle) for a in anchors]
    noises = [np.sqrt(a.variance) for a in anchors]
    shared = count+2 if refine else count
    def residual(parameters):
        checkpoint()
        fitted_length, fitted_angle = parameters[count:shared] if refine else (length, angle)
        return np.concatenate([((evaluate(parameters[:count], parameters[shared+6*i:shared+6*i+6],
                                          fitted_length, fitted_angle)-a.science)/noise).ravel()
                               for i, (a, noise, evaluate) in enumerate(zip(anchors, noises, evaluators))])

    def jacobian(parameters):
        checkpoint()
        fitted_length, fitted_angle = parameters[count:shared] if refine else (length, angle)
        shared_blocks, nuisance_blocks = [], []
        for i, (noise, evaluate) in enumerate(zip(noises, evaluators)):
            checkpoint()
            local = evaluate.jacobian(parameters[:count], parameters[shared+6*i:shared+6*i+6],
                                      fitted_length, fitted_angle, refine=refine)/noise.ravel()[:, None]
            shared_blocks.append(csr_matrix(local[:, :shared]))
            nuisance_blocks.append(csr_matrix(local[:, shared:]))
        return hstack((vstack(shared_blocks), block_diag(nuisance_blocks)), format='csr')
    # Component labels are interchangeable; dx=0 is not a physical boundary.
    lower = [.5, 1.5001 if count == 7 else 1.2, .5, -.7, -2, -2, .05][:count]
    upper = [12, 20, 2, .7, 2, 2, .95][:count]
    if refine:
        lower += [.1, angle-np.pi/2]
        upper += [32, angle+np.pi/2]
    lower += ([-np.inf]*3+[0, -3, -3])*len(anchors)
    upper += ([np.inf]*4+[3, 3])*len(anchors)
    fits = []
    for start in starts:
        checkpoint()
        fits.append(least_squares(residual, start, bounds=(lower, upper), jac=jacobian,
                                 x_scale='jac', max_nfev=300 if count == 4 else 400,
                                 ftol=1e-9, xtol=1e-9, gtol=1e-9))
    return fits


def _train(anchors: tuple[anchor_t, ...], starts: list[np.ndarray], length: float, angle: float,
           count: int, refine: bool = False) -> OptimizeResult:
    return min(_solve(anchors, starts, length, angle, count, refine), key=lambda f: float(f.fun@f.fun))


def _initializers(anchors: tuple[anchor_t, ...], length: float, angle: float) -> list[OptimizeResult]:
    nuisance = np.concatenate([_nuisance(a) for a in anchors])
    width = float(np.median([a.initial[6] for a in anchors]))
    ellipse = _train(anchors, [np.r_[width, beta, 1., 0., nuisance] for beta in (2.5, 8.)], length, angle, 4)
    symmetric = _train(anchors, [np.r_[ellipse.x[:4], dx, dy, nuisance] for dx, dy in ((.5, 0), (1.2, -.2))],
                       length, angle, 6)
    if symmetric.x[1] < 1.5001:
        raise ValueError('Training initializer has divergent first moment; asymmetric reconstruction unavailable')
    return _solve(anchors, [np.r_[symmetric.x[:6], weight, nuisance] for weight in (.35, .65)], length, angle, 7)


def _extended(anchors: tuple[anchor_t, ...], terminal: list[OptimizeResult], length: float,
              angle: float) -> tuple[OptimizeResult, search_t]:
    baseline = min(terminal, key=lambda f: float(f.fun@f.fun))
    fits = [baseline]
    labels = ['Original baseline']
    sizes = [a.science.shape[0] for a in anchors]
    status: Literal['complete', 'unavailable', 'partial'] = 'complete'
    reason = 'Same-cohort nested 41x41 starts evaluated on original windows.'
    if min(sizes) < 41 or max(sizes) == 41:
        status, reason = 'unavailable', 'Distinct nested 41x41 windows are unavailable.'
    else:
        try:
            nested = []
            for anchor in anchors:
                offset = (anchor.science.shape[0]-41)//2
                region = np.s_[offset:offset+41, offset:offset+41]
                nested.append(anchor_t(anchor.source_id, anchor.section, anchor.science[region],
                                       anchor.variance[region], anchor.initial, anchor.position_xy))
            auxiliary = _initializers(tuple(nested), length, angle)
            for origin, starts in (('Original', terminal), ('Nested 41x41', auxiliary)):
                for index, start in enumerate(starts):
                    candidate = _train(anchors, [start.x.copy()], length, angle, 7)
                    fits.append(candidate)
                    labels.append(f'{origin} continuation {index+1}')
        except (ValueError, FloatingPointError, np.linalg.LinAlgError) as exc:
            status, reason = 'partial', f'Extended search incomplete: {exc}'
    selected = min(range(len(fits)), key=lambda i: float(fits[i].fun@fits[i].fun))
    evidence = search_t(status, reason, tuple(search_candidate_t(label, float(fit.fun@fit.fun), _valid(fit))
                                             for label, fit in zip(labels, fits)), selected)
    return fits[selected], evidence


def train(anchors: tuple[anchor_t, ...], length: float, angle: float, refine: bool,
          extended_search: bool = False) -> fit_t:
    terminal = _initializers(anchors, length, angle)
    fit = min(terminal, key=lambda f: float(f.fun@f.fun))
    search = None
    if extended_search:
        fit, search = _extended(anchors, terminal, length, angle)
    fixed = fit_t(_canonical_shape(fit.x[:7]),
                  tuple(tuple(float(v) for v in row) for row in fit.x[7:].reshape(-1, 6)),
                  length, angle, _valid(fit), float(fit.fun@fit.fun), tuple(a.source_id for a in anchors), search)
    return refine_motion(anchors, fixed) if refine else fixed


def refine_motion(anchors: tuple[anchor_t, ...], fixed: fit_t) -> fit_t:
    """Refine an exact same-cohort fixed fit; caller owns source identity."""
    if tuple(a.source_id for a in anchors) != fixed.training:
        raise ValueError('Motion refinement requires the same ordered training cohort')
    length, angle = fixed.length, fixed.angle
    shape = np.array(fixed.shape)
    nuisance = np.array(fixed.nuisance).ravel()
    primary = np.array([a.initial[7:9] for a in anchors])
    median_length = float(np.median(primary[:, 0]))
    median_angle = angle+float(np.median((primary[:, 1]-angle+np.pi/2)%np.pi-np.pi/2))
    starts = [np.r_[shape, length, angle, nuisance]]
    starts += [np.r_[shape[:6], weight, median_length, median_angle, nuisance] for weight in (.35, .65)]
    fit = _train(anchors, starts, length, angle, 7, True)
    return fit_t(_canonical_shape(fit.x[:7]),
                 tuple(tuple(float(v) for v in row) for row in fit.x[9:].reshape(-1, 6)),
                 float(fit.x[7]), float(fit.x[8]), _valid(fit), float(fit.fun@fit.fun), fixed.training, fixed.search)


def validate(anchor: anchor_t, fit: fit_t, nominal_angle: float) -> validation_t:
    if anchor.source_id in fit.training:
        raise ValueError('Heldout star was used for training')
    evaluate = evaluator_t(anchor.science.shape, nominal_angle)
    noise = np.sqrt(anchor.variance)

    def residual(nuisance):
        checkpoint()
        return ((evaluate(np.array(fit.shape), nuisance, fit.length, fit.angle)-anchor.science)/noise).ravel()

    def jacobian(nuisance):
        checkpoint()
        return evaluate.nuisance_jacobian(np.array(fit.shape), nuisance,
                                          fit.length, fit.angle)/noise.ravel()[:, None]
    fitted = least_squares(residual, _nuisance(anchor), bounds=([-np.inf]*3+[0, -3, -3], [np.inf]*4+[3, 3]),
                           jac=jacobian, x_scale='jac', max_nfev=180, ftol=1e-9, xtol=1e-9, gtol=1e-9)
    residual_image = fitted.fun.reshape(anchor.science.shape)
    peak = float(abs(residual_image).max())
    reduced = float(fitted.fun@fitted.fun/(anchor.science.size-6))
    radius = (anchor.science.shape[0]-1)//2
    core = float(np.mean(residual_image[radius-16:radius+17, radius-16:radius+17]**2))
    valid = _valid(fitted)
    return validation_t(anchor.source_id, anchor.section, bool(fit.valid and valid and peak <= 8 and reduced <= 2),
                        valid, peak, reduced, core, residual_image)
