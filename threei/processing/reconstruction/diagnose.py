"""Bind prepared science and normalized motion to experimental reconstruction."""
from threei.analysis.astrometry import epoch_t
from threei.processing.frame_data import prepared_frame_t
from threei.processing.psf_catalogue import report_t
from threei.processing.psf_models import estimation_result_t, tracking_t
from threei.processing.psf_motion import rates_t, motion_t, project
from threei.processing.reconstruction.models import options_t, result_t
from threei.processing.reconstruction.selection import collect
from threei.processing.reconstruction.workflow import run
from threei.source_geometry import geometry_t


def reconstruct(frame: prepared_frame_t, estimation: estimation_result_t, geometry: geometry_t | None,
                matching: report_t | None, center_yx: tuple[float, float], options: options_t,
                rates: rates_t | None, epoch: epoch_t | None, tracking: tracking_t | None) -> result_t | None:
    if not options.enabled:
        return None
    if estimation.diagnostic_model != 'moffat':
        return result_t(None, (), ('Select Moffat diagnostics for reconstruction.',), ())
    if geometry is None:
        return result_t(None, (), ('Source section geometry unavailable.',), ())
    anchors, sections, notes = collect(frame, estimation, geometry, matching, center_yx)
    if epoch is not None:
        notes += tuple(epoch.notes)
    if not sections:
        return result_t(None, (), notes+('Target lies outside source sections.',), sections)
    if tracking is not None:
        motion = motion_t(tracking.stars_xy, 'manual', 'Manual stellar displacement over the full exposure')
    else:
        exposure = frame.metadata.exposure
        if rates is None or epoch is None or epoch.utc_isot is None or exposure is None:
            return result_t(None, (), notes+('Motion unavailable: verified rate units/frame, epoch and exposure are required. '
                                             'Supply manual stellar displacement or supported metadata.',), sections)
        try:
            motion = project(rates, geometry.sections[sections[0]], (center_yx[1], center_yx[0]),
                             epoch.utc_isot, exposure.seconds, options.equinox_jyear)
        except ValueError as exc:
            return result_t(None, (), notes+(str(exc),), sections)
    return run(anchors, motion, sections, options, notes, target_xy=(center_yx[1], center_yx[0]))
