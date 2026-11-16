"""Select contained Moffat anchors near the target's detector sections."""
import numpy as np

from threei.processing.frame_data import prepared_frame_t
from threei.processing.psf_models import estimation_result_t
from threei.processing.psf_catalogue import report_t
from threei.processing.psf_sections import membership
from threei.processing.reconstruction.models import anchor_t
from threei.source_geometry import geometry_t


def collect(frame: prepared_frame_t, estimation: estimation_result_t, geometry: geometry_t,
            matching: report_t | None, center_yx: tuple[float, float]) -> tuple[tuple[anchor_t, ...], tuple[int, ...], tuple[str, ...]]:
    # Same 97px neighbourhood used by the surrounding-profile diagnostics.
    sections = membership(geometry, (center_yx[1], center_yx[0]), 48).sections
    identities = {} if matching is None else {m.candidate_xy: m.source_id for m in matching.matches}
    anchors, notes = [], []
    if sections:
        try:
            matrices = [geometry.sections[s].celestial_wcs().pixel_scale_matrix for s in sections]
        except ValueError:
            return (), sections, ('Section celestial WCS unavailable.',)
        if any(not np.allclose(matrices[0], matrix, rtol=1e-3, atol=1e-10) for matrix in matrices[1:]):
            return (), sections, ('Local section pixel scales/orientations differ; shared native-grid reconstruction unsupported.',)
    if frame.variance is None:
        return (), sections, ('Reconstruction requires supplied variance; border noise is insufficient.',)
    if matching is None:
        notes.append('Image peaks: positions are not confirmed catalogue stars.')
    for star in estimation.stars:
        comparison = star.trail_diagnostics
        profile = None if comparison is None else comparison.moffat
        radius = 32 if comparison is None else comparison.radius
        member = membership(geometry, star.candidate_xy, radius)
        if not any(s in sections for s in member.sections):
            continue
        source_id = identities.get(star.candidate_xy, f'pixel:{star.candidate_xy[0]:.6f},{star.candidate_xy[1]:.6f}')
        reason = None
        if not member.contained:
            reason = 'stamp crosses a section boundary'
        elif profile is None or profile.parameters is None:
            reason = 'Moffat fit unavailable'
        elif profile.numerical_status != 'converged' or profile.shape_status != 'passes descriptive checks':
            reason = 'Moffat descriptive checks failed'
        if reason is not None:
            notes.append(f'{source_id}: excluded — {reason}.')
            continue
        assert profile is not None and profile.parameters is not None
        x, y = (int(round(v)) for v in star.candidate_xy)
        region = np.s_[y-radius:y+radius+1, x-radius:x+radius+1]
        if not np.all(frame.valid_mask[region]):
            notes.append(f'{source_id}: excluded — invalid/excluded pixels.')
            continue
        anchors.append(anchor_t(source_id, member.sections[0], frame.science[region], frame.variance[region], profile.parameters, star.candidate_xy))
    notes.append('Target-neighbourhood sections: '+(', '.join(f'S{s+1}' for s in sections) or 'none'))
    notes.append(f'{len(anchors)} eligible anchors; other sections are outside this local reconstruction.')
    return tuple(anchors), sections, tuple(notes)
