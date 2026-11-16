"""Concise result status, independent from target-kernel readiness."""
from threei.processing.reconstruction.models import result_t
from threei.processing.reconstruction.variation import compare
from threei.processing.reconstruction.evidence import assess, checks_t
from threei.processing.psf_models import star_fit_t


def _checks(value: checks_t) -> str:
    if not value.total:
        return 'not assessed (no heldout checks)'
    return (f'{value.passed}/{value.total}; {value.unique_sources} unique sources; '
            f'{value.numerical_failures} numerical failures')


def evidence(result: result_t, stars: tuple[star_fit_t, ...] = ()) -> str:
    value = assess(result, stars)
    lines = [f'Common numerical fit: {value.numerical_status}; {value.training_sources} training sources.',
             'Numerical kernel export checks: '+(value.export_reason or 'passed (frame assignment and target motion checked separately).'),
             'Common-model heldout: '+_checks(value.common_checks)+'.']
    for section in value.sections:
        lines.append(f'S{section.section+1}: {section.identified_anchors} identified training anchors; '
                     'common-model checks '+_checks(section.common_checks)+'; '
                     'section-model checks '+_checks(section.section_checks)+'.')
    if value.unidentified_sections:
        lines.append(f'{value.unidentified_sections} training sources have no saved section attribution.')
    support = value.support
    if support is None:
        lines.append('Spatial support: unavailable.')
    else:
        distance = '' if support.distance_px is None else f'; hull distance {support.distance_px:.2f} native px'
        lines.append(f'Spatial support: {support.status}{distance}. Geometry alone does not validate the target PSF.')
    motion = value.motion
    lines.append('Motion metadata: '+('unavailable.' if motion is None else f'{motion.status}; {motion.description}'))
    lines.append('Motion metadata and stellar refinement do not measure actual guiding accuracy.')
    environment = value.surroundings
    if not environment.total:
        lines.append('Profile surroundings: not assessed (no saved diagnostic profiles).')
    else:
        lines.append(f'Profile surroundings (all diagnostic profiles): {environment.assessed}/{environment.total} assessed; '
                     f'{environment.outliers} outlier, {environment.structured} structured; '
                     f'{environment.total-environment.assessed} unassessed. Informational; not an admission gate.')
    for comparison in value.variation:
        name = 'Common' if comparison.section is None else f'S{comparison.section+1}'
        text = comparison.reason if comparison.relative_difference is None else f'{comparison.relative_difference:.2%}'
        lines.append(f'{name} kernel variation: {text}'+
                     (f'; {comparison.reason}' if comparison.relative_difference is not None and comparison.reason else '')+'.')
    lines.extend(('Fold checks do not independently validate the full-cohort model. Repeated checks are correlated.',
                  'Kernel variation is sensitivity to training sources, not a confidence interval.',
                  'Physical target PSF: not certified by these diagnostics.'))
    return '\n'.join(lines)


def summary(result: result_t) -> str:
    common = [v for fold in result.folds if fold.section is None for v in fold.validation]
    text = ('Reconstruction: experimental stationary previews. '
            f'Common heldout checks: {sum(v.passed for v in common)}/{len(common)}. '
            'Full common export is selected explicitly in PSF settings.')
    if result.common is not None:
        from threei.processing.reconstruction.target import assessment
        text += '\n'+assessment(result)
    if result.motion is not None:
        text += '\nMotion metadata: '+result.motion.status+'. '+result.motion.description
    if result.common is None:
        text += '\n'+'\n'.join(result.notes)
    return text


def variation(result: result_t) -> str:
    lines = []
    for comparison in compare(result):
        name = 'Common' if comparison.section is None else f'S{comparison.section+1}'
        counts = ' / '.join('n/a' if count is None else str(count)
                            for count in comparison.training_counts)
        value = (comparison.reason if comparison.relative_difference is None
                 else f'{100*comparison.relative_difference:.2f}%')
        lines.append(f'{name}: {value}; training stars {counts}.')
        if comparison.relative_difference is not None and comparison.reason:
            lines.append(comparison.reason+'.')
    lines.append('Across two training folds; unit-sum stationary kernels, 65 x 65 native pixels. '
                 'Symmetric L2 difference: 2 ||K0-K1|| / (||K0||+||K1||). '
                 'Sensitivity to training stars; not a PSF confidence interval. '
                 'Does not certify the PSF at the comet.')
    return '\n'.join(lines)
