"""Derived diagnostic evidence; never selects a model or changes export policy."""
from dataclasses import dataclass
from typing import Literal

from threei.processing.psf_models import star_fit_t
from threei.processing.psf_motion import motion_t
from threei.processing.reconstruction.models import result_t, support_t, validation_t
from threei.processing.reconstruction.target import unavailability
from threei.processing.reconstruction.variation import comparison_t, compare


@dataclass(frozen=True, slots=True)
class checks_t:
    total: int
    passed: int
    unique_sources: int
    numerical_failures: int


@dataclass(frozen=True, slots=True)
class section_t:
    section: int
    identified_anchors: int
    common_checks: checks_t
    section_checks: checks_t


@dataclass(frozen=True, slots=True)
class surroundings_t:
    """All diagnostic profiles, not only the selected reconstruction anchors."""
    total: int
    assessed: int
    outliers: int
    structured: int


@dataclass(frozen=True, slots=True)
class assessment_t:
    numerical_status: Literal['unavailable', 'valid', 'failed']
    export_reason: str | None
    training_sources: int
    unidentified_sections: int
    common_checks: checks_t
    sections: tuple[section_t, ...]
    support: support_t | None
    motion: motion_t | None
    variation: tuple[comparison_t, ...]
    surroundings: surroundings_t
    physical_status: Literal['not_assessed'] = 'not_assessed'


def _checks(values: tuple[validation_t, ...]) -> checks_t:
    return checks_t(len(values), sum(v.passed for v in values),
                    len({v.source_id for v in values}), sum(not v.numerical_valid for v in values))


def assess(result: result_t, stars: tuple[star_fit_t, ...] = ()) -> assessment_t:
    """Summarize saved observations without fitting, array mutation or certification."""
    common = tuple(v for fold in result.folds if fold.section is None for v in fold.validation)
    identities = {v.source_id: v.section for v in common}
    for fold in result.folds:
        if fold.section is not None:
            identities.update((source, fold.section) for source in fold.fit.training)
    model = result.common
    training = set() if model is None else set(model.fit.training)
    sections = tuple(section_t(section, sum(identities.get(source) == section for source in training),
        _checks(tuple(v for v in common if v.section == section)),
        _checks(tuple(v for fold in result.folds if fold.section == section for v in fold.validation)))
        for section in sorted(set(result.sections) | {v.section for v in common}))
    environments = [s.trail_diagnostics.assessment.surroundings for s in stars
                    if s.trail_diagnostics is not None and s.trail_diagnostics.assessment is not None
                    and s.trail_diagnostics.assessment.surroundings is not None]
    surroundings = surroundings_t(len(stars), len(environments),
                                  sum(e.outlier for e in environments), sum(e.structured for e in environments))
    return assessment_t('unavailable' if model is None else 'valid' if model.fit.valid else 'failed',
        unavailability(result), len(training), len(training - identities.keys()), _checks(common), sections,
        None if model is None else model.support, result.motion, compare(result), surroundings)
