"""Section-stratified two-fold reconstruction retaining all failures."""
import numpy as np

from threei.operation import checkpoint
from threei.processing.reconstruction.models import anchor_t, fold_t, options_t, result_t, validate_options
from threei.processing.reconstruction.fitting import train, validate
from threei.processing.reconstruction.render import evaluator_t
from threei.processing.reconstruction.target import create
from threei.processing.psf_motion import motion_t
from threei.processing.stellar_runtime import blas_scope, run as run_workers


def run(anchors: tuple[anchor_t, ...], motion: motion_t, sections: tuple[int, ...],
        options: options_t, notes: tuple[str, ...] = (), *,
        target_xy: tuple[float, float] | None = None) -> result_t:
    validate_options(options)
    if len({a.source_id for a in anchors}) != len(anchors):
        raise ValueError('Anchor identities must be unique')
    for a in anchors:
        if (a.science.ndim != 2 or a.science.shape[0] != a.science.shape[1]
                or a.science.shape[0] < 33 or a.science.shape[0] % 2 != 1
                or a.variance.shape != a.science.shape or not np.all(np.isfinite(a.science))
                or not np.all(np.isfinite(a.variance) & (a.variance > 0))
                or len(a.initial) != 10 or not np.all(np.isfinite(a.initial))):
            raise ValueError('Invalid reconstruction anchor')
    length = float(np.hypot(*motion.stars_xy))
    angle = float(np.arctan2(motion.stars_xy[1], motion.stars_xy[0]) % np.pi)
    if not np.isfinite(length) or length > 32 or (options.motion == 'refine' and length < .1):
        return result_t(motion, (), notes+('Motion outside supported fitting bounds.',), sections)
    messages = list(notes)+['Experimental stationary reconstruction; full common export requires explicit selection.',
        'Two folds reuse the selected cohort; not independent instrument validation.',
        'Native supplied variance; no residual clipping or noise inflation.']
    if options.motion == 'refine':
        messages.append('Motion correction is trained on stars; it is not telescope telemetry.')
    groups = {s: sorted((a for a in anchors if a.section == s), key=lambda a: a.source_id) for s in sections}
    partitions = {a.source_id: i % 2 for group in groups.values() for i, a in enumerate(group)}
    jobs = []
    for section in (None, *sections):
        cohort = anchors if section is None else tuple(groups[section])
        for fold in range(2):
            training = tuple(a for a in cohort if partitions[a.source_id] == fold)
            heldout = tuple(a for a in cohort if partitions[a.source_id] != fold)
            name = 'Common' if section is None else f'S{section+1}'
            if not training or not heldout:
                messages.append(f'{name}, fold {fold+1}: insufficient anchors ({len(training)} train / {len(heldout)} heldout).')
            else:
                if len(training) < 2:
                    messages.append(f'{name}, fold {fold+1}: single training star; weak spatial evidence.')
                jobs.append((section, fold, training, heldout))
    cohorts = {tuple(a.source_id for a in training): training for _, _, training, _ in jobs}
    full_anchors = tuple(sorted(anchors, key=lambda a: a.source_id))
    full_key = tuple(a.source_id for a in full_anchors)
    if len(full_anchors) >= 2:
        cohorts[full_key] = full_anchors
    unique = list(cohorts.values())

    def fit_cohort(index):
        try:
            if options.extended_search:
                return train(unique[index], length, angle, options.motion == 'refine', extended_search=True)
            return train(unique[index], length, angle, options.motion == 'refine')
        except (ValueError, FloatingPointError, np.linalg.LinAlgError) as exc:
            return str(exc)

    trained = run_workers(fit_cohort, len(unique), 'Reconstructing PSF: training independent models',
                          parallel=True, unit='models')
    cache = dict(zip(cohorts, trained))
    if options.extended_search:
        messages.append('Extended search compares fixed-motion training costs; Refine follows selection. '
                        'No global-minimum or target-PSF certification.')
        for key, fitted in cache.items():
            if not isinstance(fitted, str) and fitted.search is not None:
                search = fitted.search
                baseline = search.candidates[0].chi2
                selected = search.candidates[search.selected]
                gain = (baseline-selected.chi2)/baseline if baseline > 0 else 0.
                messages.append(f'Extended search ({len(key)} training stars): {search.status}; '
                                f'{len(search.candidates)} candidates; selected {selected.label}; '
                                f'fixed-stage cost gain {gain:.4%}. {search.reason}')
    folds = []
    with blas_scope():
        for index, (section, fold, training, heldout) in enumerate(jobs):
            name = 'Common' if section is None else f'S{section+1}'
            checkpoint(f'Reconstructing PSF: {name}, fold {fold+1}', index, len(jobs), 'models')
            key = tuple(a.source_id for a in training)
            try:
                fit = cache[key]
                if isinstance(fit, str):
                    messages.append(f'{name}, fold {fold+1}: unavailable: {fit}')
                    continue
                validation = tuple(validate(a, fit, angle) for a in heldout)
                stationary = evaluator_t((65, 65), angle)(np.array(fit.shape), np.array([0., 0., 0., 1., 0., 0.]), 0., angle)
                folds.append(fold_t(section, fold, fit, validation, stationary))
            except (ValueError, FloatingPointError, np.linalg.LinAlgError) as exc:
                messages.append(f'{name}, fold {fold+1}: unavailable: {exc}')
            checkpoint('PSF reconstruction', index+1, len(jobs), 'models')
    common = None
    fit = cache.get(full_key)
    if fit is not None and not isinstance(fit, str):
        checkpoint('Rendering full common PSF')
        common = create(fit, full_anchors, angle, target_xy)
        if not fit.valid:
            messages.append('Full common fit failed numerical checks; export unavailable.')
    else:
        messages.append('Full common fit unavailable: '+(fit if isinstance(fit, str) else 'insufficient anchors'))
    return result_t(motion, tuple(folds), tuple(messages), sections, common)
