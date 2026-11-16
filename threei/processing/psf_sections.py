"""Section membership and descriptive PSF comparisons, independent of instruments."""
from dataclasses import dataclass

import numpy as np

from threei.source_geometry import geometry_t
from threei.processing.psf_models import star_fit_t


@dataclass(frozen=True, slots=True)
class membership_t:
    sections: tuple[int, ...]
    contained: bool


def membership(geometry: geometry_t, candidate_xy: tuple[float, float],
               radius: int) -> membership_t:
    """Use the exact rounded extraction stamp and half-open pixel bounds."""
    x, y = (int(round(v)) for v in candidate_xy)
    left, right, top, bottom = x-radius, x+radius+1, y-radius, y+radius+1
    touched = tuple(i for i, s in enumerate(geometry.sections)
                    if left < s.bounds_xy[1] and right > s.bounds_xy[0]
                    and top < s.bounds_xy[3] and bottom > s.bounds_xy[2])
    contained = False
    if len(touched) == 1:
        x0, x1, y0, y1 = geometry.sections[touched[0]].bounds_xy
        contained = x0 <= left and right <= x1 and y0 <= top and bottom <= y1
    return membership_t(touched, contained)


@dataclass(frozen=True, slots=True)
class section_summary_t:
    section: int
    candidates: int
    accepted: int
    crossing: int
    nearest_rows: tuple[int, ...]
    median_minor: float | None
    median_major: float | None
    median_rms: float | None
    angle_deg: float | None
    angle_coherence: float | None
    covariance_scatter: float | None


@dataclass(frozen=True, slots=True)
class report_t:
    membership: tuple[membership_t, ...]
    distances: tuple[float, ...]
    sections: tuple[section_summary_t, ...]


def summarize(geometry: geometry_t, stars: tuple[star_fit_t, ...],
              center_yx: tuple[float, float], radius: int, *, comparison_windows: bool = False) -> report_t:
    members = tuple(membership(geometry, s.candidate_xy,
        s.trail_diagnostics.radius if comparison_windows and s.trail_diagnostics is not None else radius) for s in stars)
    distances = tuple(float(np.hypot(s.candidate_xy[0]-center_yx[1],
                                    s.candidate_xy[1]-center_yx[0])) for s in stars)
    summaries = []
    for index in range(len(geometry.sections)):
        rows = [i for i, m in enumerate(members) if index in m.sections]
        accepted = [i for i in rows if stars[i].accepted and members[i].contained]
        nearest = tuple(sorted(accepted, key=lambda i: distances[i])[:5])
        shapes = [stars[i].shape for i in accepted if stars[i].shape is not None]
        minor = [s.fwhm_minor for s in shapes if s is not None]
        major = [s.fwhm_major for s in shapes if s is not None]
        rms = [value for i in accepted if (value := stars[i].relative_rms) is not None]
        angles = [s.angle_deg for s in shapes if s is not None and s.angle_deg is not None]
        angle = coherence = None
        if angles:
            vector = np.mean(np.exp(2j*np.radians(angles)))
            coherence = float(abs(vector))
            if coherence > 1e-6:
                angle = float(np.degrees(np.angle(vector))/2 % 180)
        covariance = [value for i in accepted if (value := stars[i].covariance) is not None]
        scatter = None
        if len(covariance) >= 2:
            mean = np.mean(covariance, axis=0)
            norm = float(np.linalg.norm(mean))
            if norm > 0:
                scatter = max(float(np.linalg.norm(c-mean)/norm) for c in covariance)
        summaries.append(section_summary_t(
            index, len(rows), len(accepted), sum(not members[i].contained for i in rows),
            nearest, float(np.median(minor)) if minor else None,
            float(np.median(major)) if major else None,
            float(np.median(rms)) if rms else None, angle, coherence, scatter))
    return report_t(members, distances, tuple(summaries))
