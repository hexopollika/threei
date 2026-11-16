"""Experimental joint-band workflow using the existing per-frame PSF operators."""
from typing import TYPE_CHECKING
from dataclasses import replace

import numpy as np

from threei.operation import checkpoint
from threei.processing.sr_regularization import create as regularization_model
from threei.processing.frame_data import frame_metadata_t
from threei.processing.sr_psf import build_observations
from threei.processing.sr_psf_runtime import regions, key as preparation_key, store_t, multiband_preparation_t
from threei.processing.sr_psf_solver import observation_t, prepare, solver_t
from threei.processing.sr_psf_diagnostics import create as diagnose
from threei.processing.sr_multiband_solver import estimate, solver_t_joint

if TYPE_CHECKING:
    from astropy.wcs import WCS
    from threei.processing.target_superres import sr_execution_cache_t, SRParams, SRResult


def rate_factor(metadata: frame_metadata_t | None) -> tuple[float, str]:
    if metadata is None:
        raise ValueError('Multi-band requires known signal units and exposure metadata')
    unit = metadata.signal_unit
    if unit in ('electron/s', 'adu/s'):
        return 1., unit
    if unit not in ('electron', 'adu') or metadata.exposure is None:
        raise ValueError('Multi-band requires known count or count-rate units and exposure')
    seconds = metadata.exposure.seconds
    if not np.isfinite(seconds) or seconds <= 0:
        raise ValueError('Multi-band exposure must be finite and positive')
    return 1./seconds, unit+'/s'


def reconstruct(cache: 'sr_execution_cache_t', params: 'SRParams', output_dtype: np.dtype,
                hr_wcs: 'WCS', reference_wcs_info: dict[str, object],
                store: store_t | None = None) -> 'SRResult':
    from threei.processing.target_superres import SRResult, sr_coverage_stats
    if not params.multiband_stationary:
        raise ValueError('Multi-band requires an explicit stationary-scene assumption')
    if not np.isfinite(params.psf_regularization) or params.psf_regularization <= 0:
        raise ValueError('Multi-band regularization must be positive')
    if not np.isfinite(params.multiband_link) or params.multiband_link < 0:
        raise ValueError('Multi-band link must be finite and nonnegative')
    bands = tuple(dict.fromkeys(frame.metadata.band_id if frame.metadata else None for frame in cache.frames))
    if any(not band for band in bands) or len(bands) < 2:
        raise ValueError('Multi-band requires at least two confirmed filters; unknown assignments are not supported')
    if params.multiband_components not in (1, 2) or params.multiband_components >= len(bands):
        raise ValueError('Multi-band components must be one or two and fewer than filters')
    factors_units = tuple(rate_factor(frame.metadata) for frame in cache.frames)
    units = {unit for _, unit in factors_units}
    if len(units) != 1:
        raise ValueError('Multi-band cannot mix ADU and electron rates')
    spatial = regularization_model(params, cache.output_footprint.hr_shape, cache.output_footprint.hr_target_yx)
    source_regions = regions(cache)
    groups = tuple(tuple(i for i, frame in enumerate(cache.frames)
                         if frame.metadata is not None and frame.metadata.band_id == band) for band in bands)
    generation = 0 if store is None else store.generation
    key = b'' if store is None else b'multi_band'+preparation_key(cache, source_regions)
    cached = None if store is None else store.get(key)
    prepared = cached if isinstance(cached, multiband_preparation_t) else None
    if prepared is None:
        raw = build_observations(cache, source_regions)
        observations = tuple(observation_t(item.operator, item.science*factor, item.weight/factor**2)
                             for item, (factor, _) in zip(raw, factors_units, strict=True))
        data = tuple(prepare(tuple(observations[i] for i in indexes), params.psf_solver == 'amg')
                     for indexes in groups)
        prepared = multiband_preparation_t(observations, source_regions, data)
    elif params.psf_solver == 'amg' and any(item.diagonal is None for item in prepared.data):
        data = tuple(prepare(tuple(prepared.observations[i] for i in indexes), True)
                     for indexes in groups)
        prepared = replace(prepared, data=data)
    observations = prepared.observations
    solvers, independent, baseline_reports = [], [], []
    for band, indexes, data in zip(bands, groups, prepared.data, strict=True):
        checkpoint(f'Independent reconstruction: {band}…')
        items = tuple(observations[i] for i in indexes)
        solver = solver_t(items, params.psf_regularization, data, spatial)
        image, _, report = solver.solve(params.psf_iterations, params.psf_solver)
        solvers.append(solver)
        independent.append(image)
        baseline_reports.append(report)
    independent = np.stack(independent)
    support = np.logical_and.reduce([solver.sensitivity > 0 for solver in solvers])
    basis = estimate(independent, support, params.multiband_components)
    joint, joint_report = solver_t_joint(tuple(solvers), basis, params.multiband_link).solve(
        independent, params.psf_iterations, params.psf_solver)
    summary = {
        'algorithm': 'multiband_fixed_subspace_v1', 'bands': list(bands),
        'components': params.multiband_components, 'link': params.multiband_link,
        'basis_origin': 'fixed from independent regularized scenes on shared sensitivity support',
        'spectral_weights': (basis.scales[:, None]*basis.weights).tolist(),
        'objective': 'sum_b [weighted_data/(N_b*s_b^2) + lambda*gradient(I_b/s_b)^2] + mu*deviation(I_b/s_b)^2',
        'component_normalization': 'orthonormal spectral columns in RMS-conditioned band coordinates; signs fixed by largest coefficient',
        'conditioning_scales': basis.scales.tolist(), 'basis_eigenvalues': basis.eigenvalues.tolist(),
        'basis_support_pixels': basis.support_pixels, 'output_unit': next(iter(units)),
        'frame_rate_factors': [factor for factor, _ in factors_units],
        'background': 'retained input background; no subtraction or fitting',
        'stationary_scene_assumed': True, 'physical_colour_calibrated': False,
        'baseline_reports': baseline_reports, 'joint_report': joint_report,
        'coverage_kind': 'per-band measured adjoint sensitivity; shared prior is not coverage',
    }
    if spatial is not None:
        summary['spatial_regularization'] = dict(spatial.report)
        summary['algorithm'] = 'multiband_spatial_fixed_subspace_v1'
        summary['objective'] = 'sum_b weighted_data/(N_b*s_b^2) + sum_edges lambda_edge*diff(I_b/s_b)^2 + mu*deviation(I_b/s_b)^2'
    results = []
    for band, indexes, solver, baseline_report, baseline, linked in zip(
            bands, groups, solvers, baseline_reports, independent, joint, strict=True):
        for variant, image in (('independent', baseline), ('joint', linked)):
            image = image.astype(output_dtype, copy=False)
            diagnostics = tuple(diagnose(observations[i], image, source_regions[i].bounds_xy,
                                         source_regions[i].center_yx) for i in indexes)
            residual = sum(float(np.sum(item.residual**2)) for item in diagnostics)
            report = dict(baseline_report)
            if variant == 'joint':
                report.update(joint_report)
                report['algorithm'] = summary['algorithm']
            report['weighted_residual'] = residual
            sensitivity = np.maximum(solver.sensitivity, 0.)
            coverage = sr_coverage_stats(image, sensitivity)
            results.append(SRResult(image, sensitivity, hr_wcs, cache.output_footprint.hr_target_yx,
                output_mode=cache.output_footprint.mode, uncovered_pixels=coverage.uncovered_pixels,
                uncovered_fraction=coverage.uncovered_fraction, zero_weight_pixels=coverage.zero_weight_pixels,
                zero_weight_fraction=coverage.zero_weight_fraction, reference_wcs_info=reference_wcs_info,
                psf_report=report, psf_diagnostics=diagnostics, band_id=band,
                band_variant=variant, multiband_report=summary))
    checkpoint()
    if store is not None:
        store.put(key, prepared, generation)
    first = results[0]
    return SRResult(first.hr_image, first.hr_weight, hr_wcs, first.hr_target_yx,
                    output_mode=first.output_mode, band_results=tuple(results), multiband_report=summary)
