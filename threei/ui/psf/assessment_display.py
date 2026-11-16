"""Text for independent informational stellar checks."""
from threei.processing.psf_models import trail_diagnostics_t


def columns(comparison: trail_diagnostics_t | None) -> list[str]:
    if comparison is None:
        return ['Not calculated']*3
    window = str(2*comparison.radius+1) if comparison.moffat is not None else 'Unavailable'
    assessment = comparison.assessment
    if assessment is None:
        return [window, 'Not assessed', 'Not assessed']
    surroundings = assessment.surroundings
    if surroundings is None:
        context = 'Not assessed'
    else:
        flags = []
        if not surroundings.complete:
            flags.append('Incomplete')
        if surroundings.outlier:
            flags.append('Outlier')
        if surroundings.structured:
            flags.append('Structured residual')
        if not surroundings.tiles:
            flags.append('Background unavailable')
        context = '; '.join(flags) or 'No warning'
    return [window, assessment.stability.status.capitalize(), context]


def description(comparison: trail_diagnostics_t | None) -> str:
    if comparison is None:
        return 'Window assessment not calculated.'
    text = comparison.window_reason+'. '
    assessment = comparison.assessment
    if assessment is None:
        return text+'Stability and surroundings not assessed in this saved result.'
    stability = assessment.stability
    text += f'Stability: {stability.status}; {stability.reason}.'
    if stability.distance2 is not None:
        text += f' Distance²={stability.distance2:.3g}, threshold={stability.limit:.3g}.'
    surroundings = assessment.surroundings
    text += '\nSurroundings: '+columns(comparison)[2]+'. '
    if surroundings is None:
        text += assessment.surroundings_reason+'. '
    else:
        text += f'97×97; available {100*surroundings.valid_fraction:.1f}%; peak={surroundings.peak:.3g} (limit 8). '
        if surroundings.tile_max is not None and surroundings.tile_limit is not None:
            text += (f'Background tiles={surroundings.tiles}; maximum={surroundings.tile_max:.3g}, '
                     f'threshold={surroundings.tile_limit:.3g}. ')
    return text+'Informational checks, conditional on the model and noise; acceptance and target PSF are unchanged.'
