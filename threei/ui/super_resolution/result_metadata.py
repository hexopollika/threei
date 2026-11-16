# Copyright (c) 2026 Sattarov T.N.
# Licensed under the MIT License
from __future__ import annotations

import numpy as np

from threei.processing import SR_OUTPUT_MODE_TARGET_ALIGNED_REFERENCE_FULL
from threei.processing import normalized_sr_output_dtype
from threei.processing import normalized_sr_output_mode
from threei.analysis.center import (
    IMAGE_CENTER_YX_KEY,
    TARGET_CENTER_CORE_FIT_MODEL_KEY,
    TARGET_CENTER_CORE_FIT_OK_KEY,
    TARGET_CENTER_CORE_FIT_SCORE_KEY,
    TARGET_CENTER_CORE_FWHM_PX_KEY,
    TARGET_CENTER_CORE_SIGMA_PX_KEY,
    TARGET_CENTER_MANUAL_CONFIRMED_KEY,
    TARGET_CENTER_METHOD_KEY,
    TARGET_CENTER_QUALITY_LABEL_KEY,
    TARGET_CENTER_QUALITY_SCORE_KEY,
    TARGET_CENTER_SEARCH_SIZE_KEY,
    TARGET_CENTER_YX_KEY,
)
from threei.ui.common.layer_types import (
    LAYER_TYPE_KEY,
    LAYER_TYPE_SR_RESULT,
)
from threei.ui.common.provenance import (
    PROVENANCE_KIND_DATA,
    append_provenance_step,
    provenance_step_t,
)
from threei.ui.layers import image_layer_adapter_t
from threei.ui.layers.metadata_policy import derived_image_metadata
from threei.ui.super_resolution.runtime import (
    _DEFAULT_VAR_TO_ERR_FLOOR,
    _DEFAULT_VAR_TO_ERR_POLICY,
)


def set_sr_layer_metadata (
    layer,
    task_result,
    role: str,
    image_center_yx: tuple [float, float] | None = None,
    sr_node_id: str | None = None,
):
    request = task_result ["request"]
    sr_result = task_result ["sr_result"]
    backend_resolution = getattr (sr_result, "backend_resolution", None)
    output_mode = normalized_sr_output_mode (
        request.get (
            "sr_output_mode",
            getattr (request ["params"], "output_mode", None),
        )
    )
    output_dtype = normalized_sr_output_dtype (
        request.get (
            "sr_output_dtype",
            getattr (request ["params"], "output_dtype", None),
        )
    )
    reference_metadata = request.get ("reference_metadata", {})
    md = derived_image_metadata (reference_metadata)
    for key in (
        TARGET_CENTER_YX_KEY,
        TARGET_CENTER_METHOD_KEY,
        TARGET_CENTER_QUALITY_LABEL_KEY,
        TARGET_CENTER_QUALITY_SCORE_KEY,
        TARGET_CENTER_SEARCH_SIZE_KEY,
        TARGET_CENTER_MANUAL_CONFIRMED_KEY,
        TARGET_CENTER_CORE_FIT_MODEL_KEY,
        TARGET_CENTER_CORE_FIT_OK_KEY,
        TARGET_CENTER_CORE_SIGMA_PX_KEY,
        TARGET_CENTER_CORE_FWHM_PX_KEY,
        TARGET_CENTER_CORE_FIT_SCORE_KEY,
        "sr_spatial_regularization",
        "frame_center_yx",
        "sr_center_yx",
        IMAGE_CENTER_YX_KEY,
    ):
        md.pop (key, None)
    md.update (
        {
            LAYER_TYPE_KEY: LAYER_TYPE_SR_RESULT,
            "sr_role": role,
            "sr_reference_layer_name": request ["reference_layer_name"],
            "sr_mode": getattr(request["params"], "mode", "classic"),
            "sr_unknown_band": getattr(request["params"], "unknown_band", ""),
            "sr_scale": int (request ["params"].scale),
            "sr_output_mode": output_mode,
            "sr_output_dtype_requested": output_dtype,
            "sr_output_dtype_used": _sr_result_image_dtype (sr_result),
            "sr_reference_output_dtype": str (request.get ("reference_output_dtype", "")),
            "sr_accumulation_dtype": "float64",
            "sr_display_limits_policy": "finite_minmax_no_clip",
            "sr_uncovered_pixels": int (getattr (sr_result, "uncovered_pixels", 0)),
            "sr_uncovered_fraction": float (getattr (sr_result, "uncovered_fraction", 0.0)),
            "sr_zero_weight_pixels": int (getattr (sr_result, "zero_weight_pixels", 0)),
            "sr_zero_weight_fraction": float (getattr (sr_result, "zero_weight_fraction", 0.0)),
            "sr_reference_wcs_info": getattr (sr_result, "reference_wcs_info", None),
            "sr_roi_radius_lr": int (request ["params"].roi_radius_lr),
            "sr_pixfrac": float (request ["params"].pixfrac),
            "sr_ibp_iters": int (request ["params"].ibp_iters),
            "sr_ibp_step": float (request ["params"].ibp_step),
            "sr_use_err": bool (request ["use_err"]),
            "sr_use_dq": bool (request ["use_dq"]),
            "sr_use_image_masks": bool(request.get("use_image_masks", False)),
            "sr_err_floor": float (request ["err_floor"]),
            "sr_var_to_err_policy": str (request.get ("var_to_err_policy", _DEFAULT_VAR_TO_ERR_POLICY)),
            "sr_var_to_err_floor": float (request.get ("var_to_err_floor", _DEFAULT_VAR_TO_ERR_FLOOR)),
            "sr_backend_requested": str (
                getattr (backend_resolution, "requested", request.get ("sr_backend", "drizzle_reference")),
            ),
            "sr_backend_used": str (
                getattr (backend_resolution, "used", request.get ("sr_backend", "drizzle_reference")),
            ),
            "sr_source_frames": list (task_result ["used_specs"]),
            "sr_hr_wcs": sr_result.hr_wcs,
        }
    )
    if sr_result.multiband_report is not None:
        md['sr_multiband_report'] = sr_result.multiband_report
        md['sr_multiband_output_base'] = request['multiband_output_base']
        md['sr_band_id'] = sr_result.band_id
        md['sr_band_variant'] = sr_result.band_variant
        md['sr_signal_unit'] = sr_result.multiband_report['output_unit']
        md['sr_multiband_context_sources'] = [
            {**{key: value for key, value in spec.items() if key != 'psf_input'},
             'psf_source_stamp': list(spec['psf_input']['source_stamp'])}
            for spec in task_result['multiband_used_specs']]
    if sr_result.psf_report is not None:
        md['sr_psf_report'] = dict(sr_result.psf_report)
        if sr_result.psf_diagnostics and role == 'hr_image':
            from threei.processing.sr_psf_diagnostics import encode
            md['sr_psf_diagnostics'] = [encode(frame, binary=True) for frame in sr_result.psf_diagnostics]
            md['sr_psf_grid_header'] = sr_result.hr_wcs.to_header().tostring()
            md['sr_psf_reference_center_yx'] = list(task_result['reference_center_yx'])
        md['sr_backend_used'] = sr_result.psf_report['algorithm']
        md['sr_backend_requested'] = sr_result.psf_report['algorithm']
        md['sr_psf_solver'] = request['params'].psf_solver
        md['sr_psf_inputs'] = list(request['psf_inputs'])
        md['sr_psf_iterations'] = request['params'].psf_iterations
        md['sr_psf_regularization'] = request['params'].psf_regularization
        if 'spatial_regularization' in sr_result.psf_report:
            md['sr_spatial_regularization'] = dict(sr_result.psf_report['spatial_regularization'])
    hr_target_yx = getattr (sr_result, "hr_target_yx", None)
    if isinstance (hr_target_yx, (tuple, list)) and len (hr_target_yx) >= 2:
        hr_target_tuple = (float (hr_target_yx [0]), float (hr_target_yx [1]))
        md ["sr_hr_target_yx"] = hr_target_tuple
        _set_sr_target_center_metadata (
            md,
            request,
            reference_metadata,
            hr_target_tuple,
        )
    else:
        raise ValueError ("sr_result.hr_target_yx is required")
    fallback_reason = getattr (backend_resolution, "fallback_reason", None)
    if fallback_reason:
        md ["sr_backend_fallback"] = str (fallback_reason)
    append_provenance_step (
        md,
        provenance_step_t (
            PROVENANCE_KIND_DATA,
            stage = "mfsr",
            method = sr_result.psf_report['algorithm'] if sr_result.psf_report is not None else str (getattr (backend_resolution, "used", request.get ("sr_backend", "drizzle_reference"))),
            summary = _sr_provenance_summary (task_result, request),
            params = _sr_provenance_params (task_result, request, backend_resolution),
        ),
    )
    if image_center_yx is not None:
        center_tuple = (float (image_center_yx [0]), float (image_center_yx [1]))
        md [IMAGE_CENTER_YX_KEY] = center_tuple
    if isinstance (sr_node_id, str) and sr_node_id:
        md ["sr_node_id"] = sr_node_id
    layer_adapter = image_layer_adapter_t (layer)
    layer_obj = layer_adapter.layer
    if layer_adapter.is_valid and layer_obj is not None:
        layer_obj.metadata = md


def _sr_provenance_summary (task_result, request) -> str:
    params = request ["params"]
    output_mode = normalized_sr_output_mode (
        request.get (
            "sr_output_mode",
            getattr (params, "output_mode", None),
        )
    )
    frame_count = _sr_used_frame_count (task_result)
    if frame_count > 0:
        summary = f"Target MFSR {_frame_count_text (frame_count)} x{int (params.scale)}"
    else:
        summary = f"Target MFSR x{int (params.scale)}"
    if params.mode == "multi_band":
        summary += " multi-band + PSF (experimental)"
    elif params.mode == "single_band_psf":
        summary += " single-band + PSF (experimental)"
    return f"{summary} {_sr_output_mode_summary (output_mode)}"


def _sr_provenance_params (task_result, request, backend_resolution) -> dict:
    params = request ["params"]
    output_mode = normalized_sr_output_mode (
        request.get (
            "sr_output_mode",
            getattr (params, "output_mode", None),
        )
    )
    output_dtype = normalized_sr_output_dtype (
        request.get (
            "sr_output_dtype",
            getattr (params, "output_dtype", None),
        )
    )
    payload = {
        "mode": getattr(params, "mode", "classic"),
        "unknown_band": getattr(params, "unknown_band", ""),
        "scale": int (params.scale),
        "frame_count": _sr_used_frame_count (task_result),
        "output_mode": output_mode,
        "output_dtype": output_dtype,
        "output_dtype_used": _sr_result_image_dtype (task_result ["sr_result"]),
        "reference_output_dtype": str (request.get ("reference_output_dtype", "")),
        "accumulation_dtype": "float64",
        "uncovered_fraction": float (
            getattr (task_result ["sr_result"], "uncovered_fraction", 0.0),
        ),
        "zero_weight_fraction": float (
            getattr (task_result ["sr_result"], "zero_weight_fraction", 0.0),
        ),
        "roi_radius_lr": int (params.roi_radius_lr),
        "pixfrac": float (params.pixfrac),
        "ibp_iters": int (params.ibp_iters),
        "ibp_step": float (params.ibp_step),
        "use_err": bool (request ["use_err"]),
        "use_dq": bool (request ["use_dq"]),
        "use_image_masks": bool(request.get("use_image_masks", False)),
        "err_floor": float (request ["err_floor"]),
        "var_to_err_policy": str (request.get ("var_to_err_policy", _DEFAULT_VAR_TO_ERR_POLICY)),
        "var_to_err_floor": float (request.get ("var_to_err_floor", _DEFAULT_VAR_TO_ERR_FLOOR)),
        "backend_requested": str (
            getattr (backend_resolution, "requested", request.get ("sr_backend", "drizzle_reference")),
        ),
        "backend_used": str (
            getattr (backend_resolution, "used", request.get ("sr_backend", "drizzle_reference")),
        ),
    }
    if params.mode in ('single_band_psf', 'multi_band'):
        payload['backend_used'] = task_result['sr_result'].psf_report['algorithm']
        payload['psf_solver'] = params.psf_solver
        payload['psf_report'] = dict(task_result['sr_result'].psf_report)
        payload['psf_iterations'] = params.psf_iterations
        payload['psf_regularization'] = params.psf_regularization
        if 'spatial_regularization' in task_result['sr_result'].psf_report:
            payload['spatial_regularization'] = dict(task_result['sr_result'].psf_report['spatial_regularization'])
        for key in ('pixfrac', 'ibp_iters', 'ibp_step', 'backend_requested'):
            payload.pop(key, None)
    if params.mode == 'multi_band':
        payload['multiband_components'] = params.multiband_components
        payload['multiband_link'] = params.multiband_link
        payload['multiband_stationary'] = params.multiband_stationary
        payload['multiband_frame_count'] = len(task_result['multiband_used_specs'])
        payload['band_id'] = task_result['sr_result'].band_id
        payload['band_variant'] = task_result['sr_result'].band_variant
    fallback_reason = getattr (backend_resolution, "fallback_reason", None)
    if fallback_reason:
        payload ["backend_fallback"] = str (fallback_reason)
    return payload


def _sr_result_image_dtype (sr_result) -> str:
    image = getattr (sr_result, "hr_image", None)
    if image is None:
        return "unknown"
    return str (np.asarray (image).dtype)


def _set_sr_target_center_metadata (
    metadata: dict,
    request,
    reference_metadata,
    hr_target_yx: tuple [float, float],
) -> None:
    metadata [TARGET_CENTER_YX_KEY] = (
        float (hr_target_yx [0]),
        float (hr_target_yx [1]),
    )
    metadata [TARGET_CENTER_METHOD_KEY] = _sr_center_method (reference_metadata)
    metadata [TARGET_CENTER_QUALITY_LABEL_KEY] = _sr_center_quality_label (
        reference_metadata
    )
    metadata [TARGET_CENTER_QUALITY_SCORE_KEY] = _sr_center_quality_score (
        reference_metadata
    )
    metadata [TARGET_CENTER_SEARCH_SIZE_KEY] = _sr_center_search_size_px (
        request,
        reference_metadata,
    )
    metadata [TARGET_CENTER_MANUAL_CONFIRMED_KEY] = bool (
        _metadata_value (
            reference_metadata,
            TARGET_CENTER_MANUAL_CONFIRMED_KEY,
            True,
        )
    )


def _sr_center_method (reference_metadata) -> str:
    value = str (
        _metadata_value (reference_metadata, TARGET_CENTER_METHOD_KEY, "manual")
    ).strip ().lower ()
    if value in {"seed", "centroid", "centroid+fit", "manual"}:
        return value
    return "manual"


def _sr_center_quality_label (reference_metadata) -> str:
    value = str (
        _metadata_value (reference_metadata, TARGET_CENTER_QUALITY_LABEL_KEY, "good")
    ).strip ().lower ()
    if value in {"fail", "weak", "good", "precise"}:
        return value
    return "good"


def _sr_center_quality_score (reference_metadata) -> float:
    value = _finite_float (
        _metadata_value (reference_metadata, TARGET_CENTER_QUALITY_SCORE_KEY, 1.0)
    )
    return 1.0 if value is None else float (value)


def _sr_center_search_size_px (request, reference_metadata) -> int:
    source_size = _finite_float (
        _metadata_value (reference_metadata, TARGET_CENTER_SEARCH_SIZE_KEY, 50)
    )
    if source_size is None or source_size <= 0.0:
        source_size = 50.0
    return max (1, int (round (source_size * _sr_scale_factor (request))))


def _sr_scale_factor (request) -> int:
    try:
        return max (1, int (getattr (request ["params"], "scale", 1)))
    except Exception:
        return 1


def _finite_float (value) -> float | None:
    try:
        parsed = float (value)
    except Exception:
        return None
    if not np.isfinite (parsed):
        return None
    return float (parsed)


def _metadata_value (metadata, key, default = None):
    if isinstance (metadata, dict):
        return metadata.get (key, default)
    getter = getattr (metadata, "get", None)
    if callable (getter):
        try:
            return getter (key, default)
        except Exception:
            return default
    return default


def _sr_used_frame_count (task_result) -> int:
    used_specs = task_result.get ("used_specs", ()) if isinstance (task_result, dict) else ()
    try:
        return max (0, int (len (used_specs)))
    except Exception:
        return 0


def _frame_count_text (count: int) -> str:
    if int (count) == 1:
        return "1 frame"
    return f"{int (count)} frames"


def _sr_output_mode_summary (output_mode: str) -> str:
    if output_mode == SR_OUTPUT_MODE_TARGET_ALIGNED_REFERENCE_FULL:
        return "full"
    return "roi"
