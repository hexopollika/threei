"""Read source FITS and produce transient PSF diagnostics, with explicitly supplied PSF assumptions."""
from contextlib import AbstractContextManager, nullcontext
from dataclasses import dataclass, replace
from typing import cast
from pathlib import Path

from threei.analysis.gaia import catalogue_t
from threei.processing.psf_catalogue import run as match_catalogue, report_t

import numpy as np

from threei.source_geometry import geometry_t
from threei.operation import checkpoint
from threei.image_exclusion import snapshot_t as image_masks_t
from threei.processing.reconstruction.models import options_t, result_t as reconstruction_t, validate_options
from threei.processing.reconstruction.diagnose import reconstruct
from threei.ui.masks.target import auto_target_mask, manual_target_mask, rasterize, make_overview, exclusion_overview_t, exclusion_t
from threei.processing.frame_data import frame_input_t, preparation_policy_t
from threei.processing.frame_preparation import prepare_frame
from threei.processing.psf_detection import detect_candidates, detection_result_t
from threei.processing.psf_estimation import estimate_psf
from threei.processing.psf_models import MAXIMUM_DISPLACEMENT, estimation_result_t, estimation_policy_t, tracking_t, diagnostic_model_t, window_policy_t
from threei.processing.stellar_profiles import diagnose
from threei.ui.super_resolution.runtime import sr_task_data_cache_t
from threei.ui.super_resolution.task_runner import import_napari_fits_hdu


@dataclass(frozen=True, slots=True)
class request_t:
    path: str
    hdu_index: int
    center_yx: tuple[float, float]
    exclusion_radius: float = 256.0
    exclusion_mode: str = "auto"
    tracking: tracking_t | None = None
    saturation: float | None = None
    candidate_mode: str = 'peaks'
    catalogue: catalogue_t | None = None
    catalogue_stamp: tuple[int, int] | None = None
    diagnostic_model: diagnostic_model_t = 'moffat'
    window_policy: window_policy_t = 'fixed65'
    reconstruction: options_t = options_t()
    image_masks: image_masks_t | None = None


@dataclass(frozen=True, slots=True)
class result_t:
    detection: detection_result_t
    estimation: estimation_result_t
    overview: exclusion_overview_t | None = None
    exclusion: exclusion_t | None = None
    matching: report_t | None = None
    geometry: geometry_t | None = None
    stamp_radius: int = 15
    reconstruction: reconstruction_t | None = None
    masked_pixels: int = 0


def run(request: request_t) -> result_t:
    validate_options(request.reconstruction)
    if request.window_policy not in ('fixed65', 'auto'):
        raise ValueError('Unknown stellar window policy')
    if request.diagnostic_model not in ('moffat', 'gaussian'):
        raise ValueError('Unknown PSF diagnostic model')
    if (not np.all(np.isfinite(request.center_yx)) or len(request.center_yx) != 2
            or (request.exclusion_mode == 'manual' and
                (not np.isfinite(request.exclusion_radius) or request.exclusion_radius <= 0))):
        raise ValueError('A finite target center and, in manual mode, positive radius are required')
    if request.exclusion_mode not in ('auto', 'manual'):
        raise ValueError('Unknown target exclusion mode')
    if request.candidate_mode not in ('peaks', 'gaia'):
        raise ValueError('Unknown candidate mode')
    if request.candidate_mode == 'gaia':
        stamp = Path(request.path).stat()
        if request.catalogue is None or request.catalogue_stamp != (stamp.st_mtime_ns, stamp.st_size):
            raise ValueError('Load the Gaia catalogue for the current source FITS first')
    fits_mod = import_napari_fits_hdu()
    if fits_mod is None:
        raise RuntimeError('FITS reader unavailable')
    operation_scope = getattr(fits_mod, 'operation_scope', None)
    progress = cast(AbstractContextManager, operation_scope(checkpoint)) if callable(operation_scope) else nullcontext()
    cache = sr_task_data_cache_t()
    try:
        with progress:
            _, loaded = cache.load_frame_data(fits_mod, path=request.path, hdu_index=request.hdu_index,
                                              var_to_err_policy='strict', var_to_err_floor=1e-6)
        if loaded.sci is None or loaded.sci.ndim != 2:
            raise ValueError('Source SCI must be a 2D image')
        y, x = request.center_yx
        if not (0 <= y < loaded.sci.shape[0] and 0 <= x < loaded.sci.shape[1]):
            raise ValueError('Target center is outside source SCI')
        image_mask = None if request.image_masks is None else request.image_masks.rasterize(loaded.sci.shape)
        masked_pixels = 0 if image_mask is None else int(np.count_nonzero(image_mask))
        frame = prepare_frame(frame_input_t(loaded.sci, exclusion_mask=image_mask, metadata=loaded.metadata,
                                            uncertainty=loaded.err, dq=loaded.dq), preparation_policy_t())
        if request.exclusion_mode == 'auto':
            target = auto_target_mask(frame.science, frame.valid_mask, request.center_yx)
        else:
            target = manual_target_mask(request.center_yx, request.exclusion_radius)
        excluded = rasterize(target, frame.science.shape)
        valid = frame.valid_mask & ~excluded
        valid.setflags(write=False)
        frame = replace(frame, valid_mask=valid)
        overview = make_overview(frame.science, excluded, target)
        radius = 15
        if request.tracking is not None:
            lengths = np.linalg.norm([request.tracking.stars_xy, request.tracking.target_xy], axis=1)
            if not np.all(np.isfinite(lengths)) or np.max(lengths) > MAXIMUM_DISPLACEMENT:
                raise ValueError(f'Maximum tracking vector length is {MAXIMUM_DISPLACEMENT:g} px')
            radius = max(radius, int(np.ceil(np.max(lengths))))
        policy = estimation_policy_t(radius=radius, saturation=request.saturation)
        if request.candidate_mode == 'gaia':
            if loaded.source_geometry is None or loaded.observation_epoch is None or request.catalogue is None:
                raise ValueError('Source geometry or observation epoch unavailable')
            matched = match_catalogue(frame, loaded.source_geometry, request.catalogue,
                                      loaded.observation_epoch, policy, request.tracking)
            estimation = diagnose(frame, matched.estimation, request.saturation, loaded.source_geometry, request.diagnostic_model, request.window_policy)
            reconstruction = reconstruct(frame, estimation, loaded.source_geometry, matched.report, request.center_yx,
                                         request.reconstruction, loaded.differential_rates, loaded.observation_epoch, request.tracking)
            stamp = Path(request.path).stat()
            if request.catalogue_stamp != (stamp.st_mtime_ns, stamp.st_size):
                raise ValueError('Source FITS changed during diagnostics; load catalogue again')
            return result_t(matched.detection, estimation, overview,
                            exclusion_t(target, frame.science.shape), matched.report, loaded.source_geometry,
                            32 if request.diagnostic_model == 'moffat' else policy.radius,
                            reconstruction, masked_pixels)
        detection = detect_candidates(frame)
        estimation = estimate_psf(frame, detection.candidates_xy, policy, request.tracking, loaded.source_geometry)
        estimation = diagnose(frame, estimation, request.saturation, loaded.source_geometry, request.diagnostic_model, request.window_policy)
        return result_t(detection, estimation, overview, exclusion_t(target, frame.science.shape),
                        geometry=loaded.source_geometry, stamp_radius=32 if request.diagnostic_model == 'moffat' else policy.radius,
                        reconstruction=reconstruct(frame, estimation, loaded.source_geometry, None, request.center_yx,
                                                   request.reconstruction, loaded.differential_rates, loaded.observation_epoch, request.tracking), masked_pixels=masked_pixels)
    finally:
        cache.dispose()
