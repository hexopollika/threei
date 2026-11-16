# Copyright (c) 2026 Sattarov T.N.
# Licensed under the MIT License
from __future__ import annotations

from threei.operation import checkpoint, operation_cancelled_t
from contextlib import AbstractContextManager, nullcontext
from typing import cast
from dataclasses import asdict
import numpy as np

import importlib
import sys
from pathlib import Path

from threei.image_exclusion import from_payload as masks_from_payload, apply_weight as apply_mask_weight
from threei.processing import SRFrame, run_target_superres
from threei.processing.frame_data import frame_metadata_t
from threei.processing.psf_payload import decode
from threei.source_file import file_stamp
from threei.ui.super_resolution.layer_queries import resolve_reference_index
from threei.ui.super_resolution.runtime import (
    _DEFAULT_VAR_TO_ERR_FLOOR,
    _DEFAULT_VAR_TO_ERR_POLICY,
    sr_task_data_cache_t,
)


def import_napari_fits_hdu ():
    try:
        return importlib.import_module ("napari_fits_hdu")
    except Exception:
        pass

    local_src = Path (__file__).resolve ().parents [3] / "napari-fits-hdu" / "src"
    if not local_src.exists ():
        return None

    local_src_str = str (local_src)
    if local_src_str not in sys.path:
        sys.path.insert (0, local_src_str)
        importlib.invalidate_caches ()

    try:
        return importlib.import_module ("napari_fits_hdu")
    except Exception:
        return None


def run_sr_task (request, task_cache: sr_task_data_cache_t | None = None):
    fits_mod = import_napari_fits_hdu ()
    if fits_mod is None:
        raise RuntimeError ("napari_fits_hdu is not available")
    if not hasattr (fits_mod, "load_fits_context"):
        raise RuntimeError ("napari_fits_hdu.load_fits_context is required")

    operation_scope = getattr(fits_mod, "operation_scope", None)
    progress_scope = cast(AbstractContextManager, operation_scope(checkpoint)) if callable(operation_scope) else nullcontext()
    with progress_scope:
        return _run_sr_task(fits_mod, request, task_cache)


def _run_sr_task(fits_mod, request, task_cache):
    cache = task_cache if isinstance (task_cache, sr_task_data_cache_t) else sr_task_data_cache_t ()

    frames = []
    err_dq_weighted_frames = 0
    used_specs = []
    warnings = list (request.get ("skipped_layers", []))

    specs = request["frame_specs"]
    psf_mode = request["params"].mode in ("single_band_psf", "multi_band")
    for index, spec in enumerate(specs):
        checkpoint("Loading frames…", index, len(specs), "frames")
        if psf_mode and (spec.get('psf_source_stamp') is None
                         or tuple(spec['psf_source_stamp']) != file_stamp(spec['fits_path'])):
            raise ValueError(f"{spec['layer_name']}: source changed after PSF assignment")
        try:
            frame_key, frame_data = cache.load_frame_data (
                fits_mod,
                path = spec ["fits_path"],
                hdu_index = int (spec ["fits_hdu_index"]),
                var_to_err_policy = str (request.get ("var_to_err_policy", _DEFAULT_VAR_TO_ERR_POLICY)),
                var_to_err_floor = float (request.get ("var_to_err_floor", _DEFAULT_VAR_TO_ERR_FLOOR)),
            )
        except operation_cancelled_t:
            raise
        except Exception as exc:
            if psf_mode:
                raise ValueError(f"{spec['layer_name']}: FITS load failed") from exc
            warnings.append (f"{spec['layer_name']}: context load failed ({exc})")
            continue

        sci_arr = frame_data.sci
        err_arr = frame_data.err
        dq_arr = frame_data.dq

        if sci_arr is None:
            warnings.append (f"{spec['layer_name']}: SCI is missing")
            continue
        if getattr (sci_arr, "ndim", None) != 2:
            warnings.append (f"{spec['layer_name']}: SCI is not 2D")
            continue
        if frame_data.wcs is None:
            warnings.append (f"{spec['layer_name']}: celestial WCS is missing")
            continue

        err_for_weight = err_arr
        dq_for_weight = dq_arr

        if err_for_weight is not None and err_for_weight.shape != sci_arr.shape:
            warnings.append (f"{spec['layer_name']}: ERR shape mismatch, ignored")
            err_for_weight = None
        if dq_for_weight is not None and dq_for_weight.shape != sci_arr.shape:
            warnings.append (f"{spec['layer_name']}: DQ shape mismatch, ignored")
            dq_for_weight = None

        weight = cache.cached_weight (
            frame_key = frame_key,
            file_stamp = frame_data.file_stamp,
            sci = sci_arr,
            err = err_for_weight,
            dq = dq_for_weight,
            use_err = bool (request ["use_err"]),
            use_dq = bool (request ["use_dq"]),
            err_floor = float (request ["err_floor"]),
        )

        if weight is not None:
            err_dq_weighted_frames += 1
        masked_pixels = 0
        if request.get("use_image_masks", False):
            masks = masks_from_payload(spec["image_masks"])
            excluded = masks.rasterize(sci_arr.shape)
            masked_pixels = int(np.count_nonzero(excluded))
            weight = apply_mask_weight(weight, excluded)

        metadata = getattr(frame_data, "metadata", frame_metadata_t())
        psf = None
        if psf_mode:
            payload = spec.get('psf_input')
            if (payload is None or payload['hdu'] != spec['fits_hdu_index']
                    or tuple(payload['center_yx']) != (spec['center_y'], spec['center_x'])
                    or tuple(spec['psf_source_stamp']) != file_stamp(spec['fits_path'])):
                raise ValueError(f"{spec['layer_name']}: invalid or changed PSF source binding")
            psf = decode(payload['psf'])
        frames.append (
            SRFrame (
                sci_image = sci_arr,
                x_center = float (spec ["center_x"]),
                y_center = float (spec ["center_y"]),
                wcs = frame_data.wcs,
                weight = weight,
                metadata = metadata,
                psf = psf,
                source_geometry = getattr(frame_data, "source_geometry", None),
            )
        )
        used_specs.append ({**{key: value for key, value in spec.items() if key != "psf_source_stamp"}, "scientific_metadata": asdict(metadata), "image_masked_pixels": masked_pixels})

    if psf_mode and (len(frames) != len(specs) or warnings):
        raise ValueError('PSF mode requires every input and valid ERR/DQ/WCS: ' + '; '.join(warnings))
    if len (frames) < 2:
        tail = ""
        if warnings:
            tail = " | " + " ; ".join (warnings [:5])
        raise RuntimeError ("Target MFSR failed: need at least 2 valid frames after FITS/WCS checks" + tail)

    weighted_frames = err_dq_weighted_frames
    if len (frames) > 1 and weighted_frames == 0:
        warnings.append (
            "Target MFSR is running without ERR/DQ weights; all valid pixels use uniform weights."
        )

    reference_index = resolve_reference_index (
        used_specs,
        reference_layer_name = str (request.get ("reference_layer_name", "")),
    )
    if reference_index < 0 or reference_index >= len (frames):
        reference_index = 0

    reference_center_yx = (
        float (used_specs [reference_index] ["center_y"]),
        float (used_specs [reference_index] ["center_x"]),
    )

    result = run_target_superres (
        frames = frames,
        params = request ["params"],
        reference_index = reference_index,
        drizzle_backend = request.get ("sr_backend", "drizzle_reference"),
        reference_output_dtype = request.get ("reference_output_dtype"),
        psf_cache = cache.psf_preparation if psf_mode else None,
    )

    if result.band_results:
        summary = result.multiband_report
        assert summary is not None
        if not summary['joint_report']['converged'] or any(not report['converged'] for report in summary['baseline_reports']):
            warnings.append('Multi-band or independent control reached the iteration limit; inspect residuals before comparing.')
        warnings.append('Experimental Multi-band: stationary scene assumed; input backgrounds retained; weights are not physically calibrated colours.')
    if psf_mode:
        for spec in specs:
            if tuple(spec['psf_source_stamp']) != file_stamp(spec['fits_path']):
                raise ValueError(f"{spec['layer_name']}: source changed during reconstruction")
    if result.psf_report is not None:
        if not result.psf_report['converged']:
            warnings.append('PSF iteration limit reached; inspect the result or increase PSF iterations.')
        warnings.append('Experimental PSF reconstruction assumes comparable calibrated surface brightness; no photometric normalization was applied.')
        for spec in specs:
            if tuple(spec['psf_source_stamp']) != file_stamp(spec['fits_path']):
                raise ValueError(f"{spec['layer_name']}: source changed during reconstruction")
    return {
        "sr_result": result,
        "used_specs": used_specs,
        "reference_center_yx": reference_center_yx,
        "warnings": warnings,
        "request": request,
    }
