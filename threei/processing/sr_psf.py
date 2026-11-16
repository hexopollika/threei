"""PSF reconstruction on a target-aligned WCS grid."""
from typing import TYPE_CHECKING

import numpy as np

from threei.operation import checkpoint
from threei.processing.sr_regularization import create as regularization_model
from threei.processing.sr_psf_operator import create
from threei.processing.sr_psf_geometry import project
from threei.processing.sr_psf_solver import observation_t, solver_t, prepare
from threei.processing.sr_psf_runtime import preparation_t, region_t, store_t, regions as get_regions, key as preparation_key
from threei.processing.sr_psf_diagnostics import create as diagnose

if TYPE_CHECKING:
    from threei.processing.target_superres import sr_execution_cache_t, SRParams


def reconstruct(cache: 'sr_execution_cache_t', params: 'SRParams', output_dtype: np.dtype,
                store: store_t | None = None):
    if params.psf_iterations < 1 or not np.isfinite(params.psf_regularization) or params.psf_regularization <= 0:
        raise ValueError('PSF iterations and regularization must be positive')
    spatial = regularization_model(params, cache.output_footprint.hr_shape, cache.output_footprint.hr_target_yx)
    regions = get_regions(cache)
    generation = 0 if store is None else store.generation
    key = b'' if store is None else preparation_key(cache, regions)
    cached = None if store is None else store.get(key)
    prepared = cached if isinstance(cached, preparation_t) else None
    if prepared is None:
        prepared = prepare_observations(cache, regions, params.psf_solver == 'amg')
    elif params.psf_solver == 'amg' and prepared.data.diagonal is None:
        prepared = preparation_t(prepared.observations, regions, prepare(prepared.observations, True))
    image, sensitivity, report = solver_t(prepared.observations, params.psf_regularization, prepared.data, spatial).solve(params.psf_iterations, params.psf_solver)
    image = image.astype(output_dtype, copy=False)
    diagnostics = tuple(diagnose(obs, image, region.bounds_xy, region.center_yx)
                        for obs, region in zip(prepared.observations, regions, strict=True))
    checkpoint()
    if store is not None:
        store.put(key, prepared, generation)
    return image, sensitivity, report, diagnostics


def prepare_observations(cache: 'sr_execution_cache_t', regions: tuple[region_t, ...],
                         with_diagonal: bool) -> preparation_t:
    observations = build_observations(cache, regions)
    return preparation_t(observations, regions, prepare(observations, with_diagonal))


def build_observations(cache: 'sr_execution_cache_t', regions: tuple[region_t, ...]) -> tuple[observation_t, ...]:
    observations = []
    scale = cache.scale
    for index, (frame, region) in enumerate(zip(cache.frames, regions, strict=True)):
        checkpoint('Preparing PSF operator…', index, len(cache.frames), 'frames')
        x0, x1, y0, y1 = region.bounds_xy
        assert frame.psf is not None
        y, x = np.mgrid[0:(y1-y0)*scale+1, 0:(x1-x0)*scale+1] / float(scale)
        mapped = project(frame, cache.ref_wcs, (x+x0, y+y0),
                         cache.output_footprint.hr_target_yx, scale)
        operator = create(cache.output_footprint.hr_shape, mapped, scale, frame.psf)
        science = np.asarray(frame.sci_image[y0:y1+1, x0:x1+1], dtype=float)
        weight = (np.ones_like(science) if frame.weight is None else
                  np.array(frame.weight[y0:y1+1, x0:x1+1], dtype=float, copy=True))
        # Reject output samples whose PSF touches unmodelled scene. Do not
        # renormalize truncated kernels or treat missing data as black sky.
        support = operator.forward(np.ones(cache.output_footprint.hr_shape))
        valid = np.isfinite(science) & np.isfinite(weight) & (weight > 0) & (support >= 1.-1e-7)
        weight[~valid] = 0.
        if not np.any(weight > 0):
            raise ValueError(f'Frame {index+1}: no valid samples with full PSF support; enlarge ROI')
        observations.append(observation_t(operator, np.where(valid, science, 0.), weight))
    return tuple(observations)
