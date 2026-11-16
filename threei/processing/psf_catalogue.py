"""Catalogue-guided PSF proposals with independently checked section translations."""
from dataclasses import dataclass, replace

import numpy as np
from astropy.wcs.utils import pixel_to_skycoord, skycoord_to_pixel

from threei.analysis.astrometry import epoch_t, propagate
from threei.analysis.gaia import catalogue_t
from threei.analysis.registration import policy_t, solution_t, solve, unique_pairs
from threei.operation import checkpoint
from threei.source_geometry import geometry_t
from threei.processing.frame_data import prepared_frame_t
from threei.processing.psf_detection import detection_result_t
from threei.processing.source_detection import extract
from threei.processing.psf_estimation import estimate_psf
from threei.processing.psf_models import estimation_policy_t, estimation_result_t, tracking_t


@dataclass(frozen=True, slots=True)
class match_t:
    source_id: str
    candidate_xy: tuple[float, float]
    residual_px: float
    group_index: int


@dataclass(frozen=True, slots=True)
class group_t:
    sections: tuple[int, ...]
    solution: solution_t
    validation_count: int = 0
    validation_rms: float | None = None
    verified: bool = False


@dataclass(frozen=True, slots=True)
class report_t:
    groups: tuple[group_t, ...]
    matches: tuple[match_t, ...]
    notes: tuple[str, ...]

    def summary(self) -> str:
        verified = sum(g.verified for g in self.groups)
        return f"Gaia: {len(self.matches)} matched candidates; {verified}/{len(self.groups)} geometry groups verified."


@dataclass(frozen=True, slots=True)
class result_t:
    detection: detection_result_t
    estimation: estimation_result_t
    report: report_t


def _groups(geometry: geometry_t) -> tuple[tuple[int, ...], ...]:
    height, width = geometry.shape_yx
    points = np.array([[0., 0.], [width-1., 0.], [0., height-1.],
                       [width-1., height-1.], [(width-1)/2, (height-1)/2]])
    groups: list[list[int]] = []
    reference_sky = []
    for index, section in enumerate(geometry.sections):
        wcs = section.celestial_wcs()
        for group, sky in zip(groups, reference_sky):
            predicted = np.column_stack(skycoord_to_pixel(sky, wcs, origin=0))
            if np.allclose(predicted, points, rtol=0, atol=1e-5):
                group.append(index)
                break
        else:
            groups.append([index])
            reference_sky.append(pixel_to_skycoord(points[:, 0], points[:, 1], wcs, origin=0))
    return tuple(tuple(group) for group in groups)


def _inside(points: np.ndarray, geometry: geometry_t, sections: tuple[int, ...],
            margin: float = 0.) -> np.ndarray:
    good = np.zeros(len(points), dtype=bool)
    for index in sections:
        x0, x1, y0, y1 = geometry.sections[index].bounds_xy
        good |= ((points[:, 0] >= x0-.5-margin) & (points[:, 0] < x1-.5+margin)
                 & (points[:, 1] >= y0-.5-margin) & (points[:, 1] < y1-.5+margin))
    return good & np.all(np.isfinite(points), axis=1)


def _distributed(points: np.ndarray, limit: int = 8) -> np.ndarray:
    if not len(points):
        return points
    chosen = [0]
    while len(chosen) < min(limit, len(points)):
        distance = np.min(np.linalg.norm(points[:, None]-points[chosen][None, :], axis=2), axis=1)
        distance[chosen] = -1
        chosen.append(int(np.argmax(distance)))
    return points[chosen]


def run(frame: prepared_frame_t, geometry: geometry_t, catalogue: catalogue_t,
        epoch: epoch_t, fitting: estimation_policy_t, tracking: tracking_t | None) -> result_t:
    if tuple(frame.science.shape) != geometry.shape_yx:
        raise ValueError("Catalogue geometry does not match source SCI")
    motion = propagate(catalogue, epoch)
    notes = list(motion.notes)
    notes.append("Catalogue matching uses header WCS plus transient per-group translations; source WCS is unchanged.")
    proposals = extract(frame, geometry)
    notes.extend(proposals.notes)
    notes.append("Catalogue associations validate positions, not PSF shape or source identity with certainty.")
    positions = np.asarray([obj.center_xy for obj in proposals.objects], dtype=float).reshape(-1, 2)
    rules = policy_t()
    groups = []
    provisional = []
    for number, sections in enumerate(_groups(geometry)):
        checkpoint("Registering catalogue geometry groups…", number, len(geometry.sections), "groups")
        projected = np.column_stack(skycoord_to_pixel(motion.sky, geometry.sections[sections[0]].celestial_wcs(), origin=0))
        selected_catalogue = np.flatnonzero(_inside(projected, geometry, sections, rules.search_radius))
        projected = projected[selected_catalogue]
        indices = np.flatnonzero(_inside(positions, geometry, sections))
        # Split before any catalogue fitting. Validation objects never enter solve.
        ordered = indices[np.lexsort((positions[indices, 0], positions[indices, 1]))]
        training = _distributed(positions[ordered[::2]], limit=128)
        solution = solve(training, projected, rules)
        group = group_t(sections, solution)
        if solution.shift_xy is None:
            groups.append(group)
            continue
        shift = np.asarray(solution.shift_xy)
        pairs = unique_pairs(positions[indices], projected, shift, rules.match_radius)
        held_out = np.isin(indices[pairs.observed], ordered[1::2])
        residuals = pairs.residuals[held_out]
        rms = float(np.sqrt(np.mean(residuals**2))) if len(residuals) else None
        span = float(np.linalg.norm(np.ptp(positions[indices[pairs.observed[held_out]]], axis=0))) if len(residuals) else 0.
        verified = (len(residuals) >= 3 and rms is not None and rms <= rules.maximum_rms
                    and span >= rules.minimum_span)
        reason = "Verified on held-out object centroids" if verified else "Insufficient or inconsistent held-out object validation"
        groups.append(replace(group, solution=replace(solution, reason=reason),
                              validation_count=len(residuals), validation_rms=rms, verified=verified))
        if not verified:
            continue
        for observed, predicted, residual in zip(pairs.observed, pairs.predicted, pairs.residuals):
            source_index = motion.source_indices[int(selected_catalogue[predicted])]
            provisional.append((int(indices[observed]), source_index, float(residual), number))
    # A source or object in more than one section projection is ambiguous.
    object_counts = {}
    source_counts = {}
    for obj, source, *_ in provisional:
        object_counts[obj] = object_counts.get(obj, 0)+1
        source_counts[source] = source_counts.get(source, 0)+1
    retained = [item for item in provisional if object_counts[item[0]] == source_counts[item[1]] == 1]
    retained.sort(key=lambda item: item[0])
    if len(retained) > 512:
        notes.append(f"Catalogue fitting limit: 512 of {len(retained)} unique objects.")
        retained = retained[:512]
    selected = tuple(proposals.objects[item[0]].center_xy for item in retained)
    # Only now ask which matched profiles are suitable for a PSF model.
    estimation = estimate_psf(frame, selected, fitting, tracking, geometry)
    matches = tuple(match_t(catalogue.sources[item[1]].source_id,
                            proposals.objects[item[0]].center_xy, item[2], item[3]) for item in retained)
    for index, group in enumerate(groups, 1):
        s = group.solution
        shift = "" if s.shift_xy is None else f"; shift X/Y={s.shift_xy[0]:.2f}/{s.shift_xy[1]:.2f} px"
        error = "" if group.validation_rms is None else f"; held-out RMS={group.validation_rms:.2f} px"
        notes.append(f"Group {index} ({len(group.sections)} sections): {s.reason}; "
                     f"anchors={s.anchor_count}, validation={group.validation_count}{shift}{error}.")
    if not matches:
        notes.append("No independently verified catalogue matches; no fallback to image peaks.")
    report = report_t(tuple(groups), matches, tuple(notes))
    detected = detection_result_t(selected, proposals.detected_count, (report.summary(),) + tuple(notes))
    return result_t(detected, estimation, report)
