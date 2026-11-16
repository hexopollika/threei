# Copyright (c) 2026 Sattarov T.N.
# Licensed under the MIT License
from __future__ import annotations

from dataclasses import dataclass


@dataclass (slots = True, frozen = True)
class mfsr_recommendation_t:
    frame_count_min: int
    frame_count_max: int | None
    scale: int
    pixfrac: float
    ibp_iters: int
    ibp_step: float

    def matches (self, frame_count: int) -> bool:
        if int (frame_count) < int (self.frame_count_min):
            return False
        if self.frame_count_max is None:
            return True
        return int (frame_count) <= int (self.frame_count_max)


_MFSR_RECOMMENDATIONS: tuple [mfsr_recommendation_t, ...] = (
    mfsr_recommendation_t (2, 3, scale = 1, pixfrac = 1.0, ibp_iters = 0, ibp_step = 1.0),
    mfsr_recommendation_t (4, 5, scale = 2, pixfrac = 0.95, ibp_iters = 0, ibp_step = 1.0),
    mfsr_recommendation_t (6, 8, scale = 2, pixfrac = 0.85, ibp_iters = 1, ibp_step = 0.75),
    mfsr_recommendation_t (9, 12, scale = 2, pixfrac = 0.75, ibp_iters = 1, ibp_step = 0.75),
    mfsr_recommendation_t (13, 20, scale = 3, pixfrac = 0.70, ibp_iters = 2, ibp_step = 0.60),
    mfsr_recommendation_t (21, None, scale = 3, pixfrac = 0.60, ibp_iters = 3, ibp_step = 0.50),
)


def recommended_mfsr_settings (frame_count: int) -> mfsr_recommendation_t | None:
    resolved_frame_count = int (frame_count)
    if resolved_frame_count < 2:
        return None
    for recommendation in _MFSR_RECOMMENDATIONS:
        if recommendation.matches (resolved_frame_count):
            return recommendation
    return _MFSR_RECOMMENDATIONS [-1]


def format_mfsr_recommendation_text (
    frame_count: int,
    recommendation: mfsr_recommendation_t | None,
) -> str:
    if recommendation is None:
        return "Recommendations appear when at least 2 FITS frames are selected."
    return (
        f"Recommended for {int (frame_count)} frames: "
        f"scale {int (recommendation.scale)}, "
        f"pixfrac {float (recommendation.pixfrac):.2f}, "
        f"IBP {int (recommendation.ibp_iters)} "
        f"(step {float (recommendation.ibp_step):.2f})."
    )


__all__ = [
    "format_mfsr_recommendation_text",
    "mfsr_recommendation_t",
    "recommended_mfsr_settings",
]


@dataclass(frozen=True, slots=True)
class profile_t:
    values: tuple[tuple[str, int | float], ...]
    explanation: str


def band_hint(metadata: dict) -> str | None:
    """Visible header grouping only; reconstruction still validates source FITS."""
    identity = metadata.get('band_id')
    if isinstance(identity, str) and identity.strip():
        return identity.strip()
    header = metadata.get('fits_header_summary')
    if not isinstance(header, dict):
        return None
    instrument = str(header.get('INSTRUME', '') or '').strip()
    if not instrument:
        return None
    keys = ('FILTER',) if 'FILTER' in header else ('FILTER1', 'FILTER2')
    filters = []
    for key in keys:
        value = str(header.get(key, '') or '').strip()
        if not value or value.lower() in ('none', 'unknown', 'n/a'):
            if key in header:
                return None
            continue
        if not value.lower().startswith(('open', 'clear')):
            filters.append(value)
    return instrument+':'+ '+'.join(filters) if filters else None


def starting_profile(mode: str, bands: tuple[str | None, ...]) -> profile_t | None:
    if len(bands) < 2:
        return None
    if mode in ('classic', 'single_band'):
        recommendation = recommended_mfsr_settings(len(bands))
        assert recommendation is not None
        return profile_t((('scale_spin', recommendation.scale),
                          ('pixfrac_spin', recommendation.pixfrac),
                          ('ibp_iters_spin', recommendation.ibp_iters),
                          ('ibp_step_spin', recommendation.ibp_step)),
                         format_mfsr_recommendation_text(len(bands), recommendation)
                         +' Count-based heuristic; shifts and noise are not assessed.')
    counts = {band: bands.count(band) for band in dict.fromkeys(bands) if band is not None}
    unknown = bands.count(None)
    if mode == 'single_band_psf':
        minimum = len(bands) if len(counts) <= 1 and not unknown else 1
    elif mode == 'multi_band':
        minimum = min(counts.values()) if counts and not unknown else 1
    else:
        return None
    scale = 1 if minimum < 4 else 2
    values = (('scale_spin', scale), ('psf_regularization', .01), ('psf_iterations', 500))
    if mode == 'multi_band':
        values += (('multiband_components', 1),)
    grouping = ', '.join(f'{band}: {count}' for band, count in counts.items())
    if unknown:
        grouping += f'; {unknown} unknown filter(s)'
    text = (f'Starting profile: {len(bands)} frames; header groups [{grouping}]. '
            f'Scale {scale}, regularization 0.01, iteration cap 500.')
    if mode == 'multi_band':
        text += ' One shared component; coupling is selected separately.'
    text += (' Count-based heuristic, not a fitted optimum or resolution estimate. '
             'Shifts, noise and PSF quality are not assessed; inspect convergence and residuals. '
             'Solver and scene assumption are unchanged.')
    return profile_t(values, text)


COUPLING_PROFILES: tuple[tuple[str, str, float], ...] = (
    ('off', 'No coupling — control (0)', 0.),
    ('weak', 'Weak (0.003)', .003),
    ('moderate', 'Moderate (0.01)', .01),
    ('strong', 'Strong — experimental (0.03)', .03),
)


def coupling_value(key: str) -> float | None:
    return next((value for identity, _, value in COUPLING_PROFILES if identity == key), None)


def coupling_choice(value: float) -> str:
    return next((identity for identity, _, number in COUPLING_PROFILES if number == value), 'custom')


def coupling_available(key: str, value: float) -> bool:
    return key == 'custom' or coupling_value(key) == value
