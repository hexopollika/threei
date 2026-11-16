# Copyright (c) 2026 Sattarov T.N.
# Licensed under the MIT License
from __future__ import annotations

import numpy as np

from threei.processing.radial_profile import (
    radial_profile_request_t,
    radial_profile_runtime_t,
)
from threei.ui.common.provenance import (
    PROVENANCE_KIND_DATA,
    provenance_pending_step_metadata,
    provenance_step_t,
)
from threei.ui.derived_image.panel import derived_image_panel_base_t
from threei.ui.derived_image.result_controller import result_domain_widget_controller_t
from threei.ui.filters.radial_profile_panel_controller import (
    radial_profile_panel_controller_t,
)
from threei.ui.filters.radial_profile_params import (
    _radial_profile_request_params_t,
)
from threei.ui.filters.radial_profile_widgets import radial_profile_panel_widgets_t


class radial_profile_result_controller_t(result_domain_widget_controller_t):
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.runtime = radial_profile_runtime_t()
        self._radial_profile_auto_contrast_layer_id: int | None = None
        self._radial_profile_auto_contrast_clip: float | None = None
        self._radial_profile_auto_contrast_limits: tuple[float, float] | None = None

    def mark_base_dirty(self):
        self.runtime.invalidate_all()

    def compute_image(
        self,
        request,
        mode: str,
        source_data,
        work_data,
        preview_window,
    ):
        del work_data
        params = _radial_profile_request_params_t.from_request(request)
        output_window = preview_window if self._is_windowed_mode(mode) else None
        radial_result = self.runtime.compute(
            radial_profile_request_t(
                image=source_data,
                center_yx=params.target_center_yx,
                bin_width_px=params.bin_width_px,
                profile_smoothing_sigma_px=params.profile_smoothing_sigma_px,
                output_window_yx=output_window,
                backend=params.backend,
                profile_masks=params.profile_masks,
                radius_mode=params.radius_mode,
                processing_radius_px=params.processing_radius_px,
                output_mode=params.output_mode,
                division_eps=params.division_eps,
                algorithm_version=params.algorithm_version,
            )
        )
        auto_contrast_limits = _finite_display_limits(
            radial_result.image,
            params.clip,
            radial_result.output_mode,
        )
        return {
            "image": radial_result.image,
            "radial_profile_auto_contrast_limits": auto_contrast_limits,
            "contrast_limits_range_seed": auto_contrast_limits,
            "radial_profile_clip": float(params.clip),
            "contrast_limits_neutral": _contrast_neutral(radial_result.output_mode),
            "metadata": _radial_profile_metadata(
                params,
                radial_result.profile_statistic,
                radial_result.backend_resolution,
            ),
        }

    def cleanup(self):
        self.runtime.invalidate_all()
        super().cleanup()

    def _is_windowed_mode(self, mode: str) -> bool:
        return str(mode) in {self.PREVIEW_MODE, self.ROI_MODE}

    def result_contrast_limits(self, result, result_range):
        del result_range
        return result.get("radial_profile_auto_contrast_limits")

    def _apply_result_domain_controls(self, out_layer, result) -> None:
        result_range = self.result_contrast_limits_range(result)
        result_range_changed = self._result_range_changed_for_auto_layer(
            out_layer,
            result_range,
        )
        if result_range is not None:
            self._apply_contrast_limits_range(out_layer, result_range)

        if result_range_changed:
            return
        if not self._should_apply_auto_contrast(out_layer, result):
            return
        contrast_limits = result.get("radial_profile_auto_contrast_limits")
        if contrast_limits is None:
            return
        if result_range is not None:
            contrast_limits = self._clamp_limits_to_range(
                contrast_limits,
                result_range,
            )
        self._apply_contrast_limits(out_layer, contrast_limits)
        self._remember_auto_contrast(out_layer, result, contrast_limits)

    def _result_range_changed_for_auto_layer(self, out_layer, result_range) -> bool:
        if (
            getattr(self, "_radial_profile_auto_contrast_layer_id", None)
            != int(id(out_layer))
        ):
            return False
        next_range = self._normalized_contrast_limits(result_range)
        if next_range is None:
            return False
        try:
            current_range = out_layer.contrast_limits_range
        except Exception:
            current_range = None
        return not _contrast_limits_close(
            self._normalized_contrast_limits(current_range),
            next_range,
        )

    def _initialize_full_result_contrast_controls(
        self,
        out_layer,
        contrast_policy,
        contrast_context,
    ) -> None:
        del contrast_policy
        self._apply_result_domain_controls(out_layer, contrast_context.result)

    def _should_apply_auto_contrast(self, out_layer, result) -> bool:
        auto_limits = result.get("radial_profile_auto_contrast_limits")
        if auto_limits is None:
            return False
        layer_id = int(id(out_layer))
        remembered_layer_id = getattr(
            self,
            "_radial_profile_auto_contrast_layer_id",
            None,
        )
        if remembered_layer_id != layer_id:
            return True
        clip = _normalized_clip_value(result.get("radial_profile_clip"))
        remembered_clip = getattr(self, "_radial_profile_auto_contrast_clip", None)
        if clip is None:
            return False
        if remembered_clip is None:
            return True
        if abs(float(clip) - float(remembered_clip)) > 1.0e-9:
            return True
        remembered_limits = getattr(
            self,
            "_radial_profile_auto_contrast_limits",
            None,
        )
        try:
            current_limits = out_layer.contrast_limits
        except Exception:
            current_limits = None
        return _contrast_limits_close(
            self._normalized_contrast_limits(current_limits),
            remembered_limits,
        )

    def _remember_auto_contrast(self, out_layer, result, contrast_limits) -> None:
        self._radial_profile_auto_contrast_layer_id = int(id(out_layer))
        self._radial_profile_auto_contrast_clip = _normalized_clip_value(
            result.get("radial_profile_clip")
        )
        self._radial_profile_auto_contrast_limits = self._normalized_contrast_limits(
            contrast_limits
        )


def _radial_profile_metadata(
    params: "_radial_profile_request_params_t",
    profile_statistic: str,
    backend_resolution,
) -> dict:
    metadata = {
        "pipeline_radial_profile_algorithm_version": params.algorithm_version,
        "pipeline_radial_profile_model": (
            "pchip_effective_r2" if params.algorithm_version == 2 else "stepped"
        ),
        "pipeline_radial_profile_backend_requested": str(backend_resolution.requested),
        "pipeline_radial_profile_backend_used": str(backend_resolution.used),
        "pipeline_radial_profile_profile_statistic": str(profile_statistic),
        "pipeline_radial_profile_output_mode": str(params.output_mode),
        "pipeline_radial_profile_output_formula": _output_formula(params.output_mode),
        "pipeline_radial_profile_division_eps": float(params.division_eps),
        "pipeline_radial_profile_radius_mode": str(params.radius_mode),
        "pipeline_radial_profile_processing_radius_px": (
            float(params.processing_radius_px)
            if params.processing_radius_px is not None
            else None
        ),
        "pipeline_radial_profile_mask_count": len(params.profile_masks),
        "pipeline_radial_profile_masks": tuple(
            _ellipse_mask_metadata(mask) for mask in params.profile_masks
        ),
    }
    if backend_resolution.fallback_reason:
        metadata["pipeline_radial_profile_backend_fallback"] = str(
            backend_resolution.fallback_reason
        )
    metadata.update(
        provenance_pending_step_metadata(
            provenance_step_t(
                PROVENANCE_KIND_DATA,
                stage="radial_profile",
                method=str(backend_resolution.used),
                summary=_radial_profile_methods_summary(params, profile_statistic),
                params={
                    "algorithm_version": params.algorithm_version,
                    "radial_model": (
                        "pchip_effective_r2" if params.algorithm_version == 2 else "stepped"
                    ),
                    "backend_requested": str(backend_resolution.requested),
                    "backend_used": str(backend_resolution.used),
                    "profile_statistic": str(profile_statistic),
                    "output_mode": str(params.output_mode),
                    "output_formula": _output_formula(params.output_mode),
                    "division_eps": float(params.division_eps),
                    "bin_width_px": float(params.bin_width_px),
                    "profile_smoothing_sigma_px": float(params.profile_smoothing_sigma_px),
                    "clip": float(params.clip),
                    "target_center_yx": tuple(params.target_center_yx),
                    "radius_mode": str(params.radius_mode),
                    "processing_radius_px": (
                        float(params.processing_radius_px)
                        if params.processing_radius_px is not None
                        else None
                    ),
                    "mask_count": len(params.profile_masks),
                    "masks": tuple(
                        _ellipse_mask_metadata(mask) for mask in params.profile_masks
                    ),
                },
            )
        )
    )
    return metadata


def _radial_profile_methods_summary(
    params: "_radial_profile_request_params_t",
    profile_statistic: str,
) -> str:
    return (
        f"{_output_label(params.output_mode)} "
        f"({str(profile_statistic)}, "
        f"{'continuous PCHIP' if params.algorithm_version == 2 else 'legacy stepped'}, "
        f"bin={float(params.bin_width_px):g}px, "
        f"smooth={float(params.profile_smoothing_sigma_px):g}px"
        f"{_radius_mode_summary(params)}"
        f"{_mask_summary(params)})"
    )


def _ellipse_mask_metadata(mask) -> dict:
    return {
        "shape": "ellipse",
        "center_yx": tuple(mask.center_yx),
        "radius_yx": tuple(mask.radius_yx),
        "angle_deg": float(mask.angle_deg),
    }


def _mask_summary(params: "_radial_profile_request_params_t") -> str:
    mask_count = len(params.profile_masks)
    if mask_count <= 0:
        return ""
    if mask_count == 1:
        return ", 1 mask"
    return f", {mask_count} masks"


def _finite_display_limits(
    image: np.ndarray,
    clip: float,
    output_mode: str,
) -> tuple[float, float]:
    values = np.asarray(image)
    finite = values[np.isfinite(values)]
    if finite.size <= 0:
        return (-1.0, 1.0)
    resolved_clip = max(0.0, min(50.0, float(clip)))
    lo, hi = np.percentile(finite, (resolved_clip, 100.0 - resolved_clip))
    if str(output_mode) == "radial_profile_division":
        return _expanded_limits(float(lo), float(hi), neutral=1.0)
    display_abs = max(abs(float(lo)), abs(float(hi)), 1.0e-6)
    return (-display_abs, display_abs)


def _contrast_neutral(output_mode: str) -> float:
    if str(output_mode) == "radial_profile_division":
        return 1.0
    return 0.0


def _expanded_limits(lo: float, hi: float, *, neutral: float) -> tuple[float, float]:
    if not np.isfinite(lo) or not np.isfinite(hi):
        return (float(neutral) - 1.0, float(neutral) + 1.0)
    resolved_lo = min(float(lo), float(hi), float(neutral))
    resolved_hi = max(float(lo), float(hi), float(neutral))
    if abs(resolved_hi - resolved_lo) <= 1.0e-9:
        return (float(neutral) - 1.0e-6, float(neutral) + 1.0e-6)
    return (resolved_lo, resolved_hi)


def _output_label(output_mode: str) -> str:
    if output_mode == "radial_profile_division":
        return "Division by radial profile"
    if output_mode == "relative_radial_residual":
        return "Relative radial residual"
    return "Radial residual"


def _output_formula(output_mode: str) -> str:
    if output_mode == "radial_profile_division":
        return "source / radial_model"
    if output_mode == "relative_radial_residual":
        return "source / radial_model - 1"
    return "source - radial_model"


def _normalized_clip_value(value) -> float | None:
    try:
        clip = float(value)
    except Exception:
        return None
    if not np.isfinite(clip):
        return None
    return max(0.0, min(50.0, clip))


def _contrast_limits_close(
    left: tuple[float, float] | None,
    right: tuple[float, float] | None,
) -> bool:
    if left is None or right is None:
        return False
    return (
        abs(float(left[0]) - float(right[0])) <= 1.0e-9
        and abs(float(left[1]) - float(right[1])) <= 1.0e-9
    )


def _radius_mode_summary(params: "_radial_profile_request_params_t") -> str:
    if params.radius_mode == "none" or params.processing_radius_px is None:
        return ""
    label_by_mode = {
        "profile": "profile radius",
        "result": "result radius",
        "profile_and_result": "profile+result radius",
    }
    label = label_by_mode.get(str(params.radius_mode), "radius")
    return f", {label}={float(params.processing_radius_px):g}px"


class radial_profile_filter_panel_t(derived_image_panel_base_t):
    controller_cls = radial_profile_result_controller_t
    output_suffix = "radial profile"

    def build_widget(self):
        panel_controller = radial_profile_panel_controller_t(
            current_base_layer=self.current_base_layer,
            preview_size=self.preview_size,
            submit_request=self.submit_request,
            target_center_getter=self.controller.target_center_getter,
            mask_snapshot_getter=self.mask_snapshot_getter,
            viewer=self.controller.viewer,
        )
        return panel_controller.create_widget()

    def _attach_pipeline_callbacks(self, widget):
        super()._attach_pipeline_callbacks(widget)
        base_cleanup = getattr(widget, "_pipeline_cleanup", None)
        panel_controller = getattr(widget, "_pipeline_panel_controller", None)

        def _cleanup():
            cleanup = getattr(panel_controller, "cleanup", None)
            if callable(cleanup):
                cleanup()
            if callable(base_cleanup):
                base_cleanup()

        widget._pipeline_cleanup = _cleanup

        def _visibility_changed(visible):
            set_visible = getattr(panel_controller, "set_visible", None)
            if callable(set_visible):
                set_visible(bool(visible))

        widget._pipeline_visibility_changed = _visibility_changed


__all__ = [
    "_radial_profile_request_params_t",
    "radial_profile_filter_panel_t",
    "radial_profile_panel_controller_t",
    "radial_profile_panel_widgets_t",
    "radial_profile_result_controller_t",
]
