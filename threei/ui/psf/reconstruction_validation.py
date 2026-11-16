"""Validate saved experimental reconstruction without recomputing it."""
import numpy as np

from threei.processing.reconstruction.models import options_t, result_t


def validate_result(result: result_t | None, options: options_t) -> None:
    if result is None:
        return
    if not options.enabled:
        raise ValueError('Unexpected saved reconstruction')
    motion = result.motion
    if motion is not None:
        if (not np.all(np.isfinite(motion.stars_xy)) or np.hypot(*motion.stars_xy) > 32
                or (motion.exposure_seconds is not None and
                    (not np.isfinite(motion.exposure_seconds) or motion.exposure_seconds <= 0))):
            raise ValueError('Invalid saved reconstruction motion')
        if motion.rates is not None:
            rates = motion.rates
            if not np.all(np.isfinite((rates.ra_deg_per_second, rates.dec_deg_per_second))):
                raise ValueError('Invalid saved angular rates')
            if rates.frame == 'FK5' and (rates.equinox_jyear is None or not np.isfinite(rates.equinox_jyear)
                                        or not 1800 <= rates.equinox_jyear <= 2200):
                raise ValueError('Missing saved differential-rate equinox')
            if motion.status == 'assumed' and (rates.frame != 'FK5' or rates.equinox_jyear != 2000):
                raise ValueError('Invalid assumed equinox provenance')
    keys = [(fold.section, fold.fold) for fold in result.folds]
    if len(keys) != len(set(keys)) or len(result.sections) != len(set(result.sections)) or any(s < 0 for s in result.sections):
        raise ValueError('Invalid reconstruction sections/folds')
    for fold in result.folds:
        fit = fold.fit
        if fold.fold not in (0, 1) or (fold.section is not None and fold.section not in result.sections):
            raise ValueError('Invalid reconstruction fold')
        _validate_fit(fit, fold.stationary, 65, motion, options)
        if len({v.source_id for v in fold.validation}) != len(fold.validation) or not fold.validation:
            raise ValueError('Duplicate or absent heldout identities')
        for value in fold.validation:
            if (value.source_id in fit.training or value.section not in result.sections
                    or (fold.section is not None and value.section != fold.section)
                    or not np.all(np.isfinite((value.peak, value.reduced_chi2, value.core_mse)))
                    or min(value.peak, value.reduced_chi2, value.core_mse) < 0
                    or value.residual.ndim != 2 or value.residual.shape[0] != value.residual.shape[1]
                    or value.residual.shape[0] < 33 or value.residual.shape[0] % 2 != 1
                    or not np.all(np.isfinite(value.residual))
                    or value.passed != bool(fit.valid and value.numerical_valid and value.peak <= 8 and value.reduced_chi2 <= 2)):
                raise ValueError('Invalid reconstruction heldout evidence')
            radius = (value.residual.shape[0]-1)//2
            observed = (float(abs(value.residual).max()), float(np.sum(value.residual**2)/(value.residual.size-6)),
                        float(np.mean(value.residual[radius-16:radius+17, radius-16:radius+17]**2)))
            if not np.allclose(observed, (value.peak, value.reduced_chi2, value.core_mse), rtol=1e-10, atol=1e-12):
                raise ValueError('Saved residual metrics differ from residual array')

    if result.common is not None:
        model = result.common
        _validate_fit(model.fit, model.kernel, 129, motion, options)
        if (not np.isclose(model.kernel.sum(), 1., rtol=1e-12, atol=1e-12)
                or not np.all(np.isfinite((model.energy129, model.energy257)))
                or not 0 < model.energy129 <= model.energy257):
            raise ValueError('Invalid full common kernel energy')
        common = [fold for fold in result.folds if fold.section is None]
        identities = set().union(*(set(fold.fit.training) | {v.source_id for v in fold.validation} for fold in common))
        if common and set(model.fit.training) != identities:
            raise ValueError('Full common cohort differs from validation cohort')
        evidence = model.support
        if (len(evidence.positions_xy) not in (0, len(model.fit.training))
                or not np.all(np.isfinite(evidence.positions_xy))
                or (evidence.target_xy is not None and not np.all(np.isfinite(evidence.target_xy)))):
            raise ValueError('Invalid common spatial evidence')
        from threei.processing.reconstruction.target import support
        expected = support(evidence.positions_xy, evidence.target_xy)
        if expected != evidence:
            raise ValueError('Saved spatial support differs from anchor positions')
        from threei.processing.reconstruction.render import evaluator_t
        assert motion is not None
        angle = float(np.arctan2(motion.stars_xy[1], motion.stars_xy[0]) % np.pi)
        rendered = evaluator_t((257, 257), angle)(np.array(model.fit.shape), np.array([0., 0., 0., 1., 0., 0.]), 0., model.fit.angle)
        small = rendered[64:193, 64:193]
        if (not np.allclose(model.kernel, small/small.sum(), rtol=1e-12, atol=1e-14)
                or not np.allclose((model.energy129, model.energy257), (small.sum(), rendered.sum()), rtol=1e-12, atol=1e-14)):
            raise ValueError('Saved common kernel differs from fitted model')


def _validate_fit(fit, image, size, motion, options):
    if (motion is None or len(fit.shape) != 7 or len(fit.training) != len(fit.nuisance) or not fit.training
            or len(set(fit.training)) != len(fit.training)
            or not np.all(np.isfinite((*fit.shape, fit.length, fit.angle, fit.chi2)))
            or not 0 <= fit.length <= 32 or fit.chi2 < 0
            or np.any(np.array(fit.shape) < [.5, 1.5001, .5, -.7, 0, -2, .05])
            or np.any(np.array(fit.shape) > [12, 20, 2, .7, 2, 2, .95])
            or image.shape != (size, size) or not np.all(np.isfinite(image) & (image >= 0))
            or image.sum() <= 0):
        raise ValueError('Invalid reconstruction fit/preview')
    for nuisance in fit.nuisance:
        if (len(nuisance) != 6 or not np.all(np.isfinite(nuisance))
                or nuisance[3] < 0 or max(abs(v) for v in nuisance[4:]) > 3):
            raise ValueError('Invalid reconstruction nuisance parameters')
    search = fit.search
    if options.extended_search != (search is not None):
        raise ValueError('Saved search evidence differs from reconstruction options')
    if search is not None:
        costs = [candidate.chi2 for candidate in search.candidates]
        if (not costs or len(costs) > 5 or not np.all(np.isfinite(costs)) or min(costs) < 0
                or len({candidate.label for candidate in search.candidates}) != len(costs)
                or not 0 <= search.selected < len(costs)
                or costs[search.selected] != min(costs)
                or search.candidates[0].label != 'Original baseline'
                or not search.reason
                or (search.status == 'complete' and len(costs) != 5)
                or (search.status == 'unavailable' and (len(costs) != 1 or search.selected != 0))):
            raise ValueError('Invalid saved extended search evidence')
        if options.motion == 'fixed' and (fit.chi2 != costs[search.selected]
                or fit.valid != search.candidates[search.selected].valid):
            raise ValueError('Fixed fit differs from selected search candidate')
    if options.motion == 'fixed':
        nominal_angle = float(np.arctan2(motion.stars_xy[1], motion.stars_xy[0]))
        if (not np.isclose(fit.length, np.hypot(*motion.stars_xy), rtol=1e-12, atol=1e-12)
                or abs(np.sin(fit.angle-nominal_angle)) > 1e-12):
            raise ValueError('Fixed reconstruction motion differs from saved input')
