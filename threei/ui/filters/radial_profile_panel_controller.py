# Copyright (c) 2026 Sattarov T.N.
# Licensed under the MIT License
from __future__ import annotations

import numpy as np

from threei.processing.radial_profile import (
    normalized_radial_profile_ellipse_mask,
    normalized_radial_profile_radius_mode,
    radial_profile_ellipse_mask_t,
)
from threei.processing.radial_profile_backends import (
    default_radial_profile_backend_for_ui,
)
from threei.ui.filters.radial_profile_params import (
    DEFAULT_DIVISION_EPS,
    _radial_profile_request_params_t,
)
from threei.ui.filters.radial_profile_widgets import radial_profile_panel_widgets_t


class radial_profile_panel_controller_t:
    def __init__(
        self,
        *,
        current_base_layer,
        preview_size,
        submit_request,
        target_center_getter,
        mask_snapshot_getter=None,
        viewer=None,
    ):
        self._current_base_layer = current_base_layer
        self._preview_size = preview_size
        self._submit_request = submit_request
        self._target_center_getter = target_center_getter
        self._mask_snapshot_getter = mask_snapshot_getter
        self._viewer = viewer
        self._widget = None
        self._panel_visible = True
        self.algorithm_version = 2

    def create_widget(self):
        self._widget = radial_profile_panel_widgets_t.create(self.on_widget_changed)
        self._widget._pipeline_panel_controller = self
        self._widget._pipeline_submit_current = self.submit_current
        return self._widget

    def submit_current(self):
        panel_widgets = getattr(self._widget, "_radial_profile_panel_widgets", None)
        submit_current = getattr(panel_widgets, "submit_current", None)
        if callable(submit_current):
            submit_current()

    def cleanup(self) -> None:
        return None

    def set_visible(self, visible: bool) -> None:
        self._panel_visible = bool(visible)

    def current_target_center(self):
        if not callable(self._target_center_getter):
            return None
        try:
            center = self._target_center_getter()
        except Exception:
            return None
        if (
            isinstance(center, (tuple, list, np.ndarray))
            and len(center) >= 2
            and np.isfinite(center[0])
            and np.isfinite(center[1])
        ):
            return (float(center[0]), float(center[1]))
        return None

    def on_widget_changed(
        self,
        backend=None,
        output_mode="radial_residual",
        division_eps=DEFAULT_DIVISION_EPS,
        bin_width_px=1.0,
        profile_smoothing_sigma_px=1.0,
        clip=0.0,
        radius_mode="none",
        processing_radius_px=0.0,
    ):
        current_base_layer = self._current_base_layer()
        if current_base_layer is None:
            return
        center = self.current_target_center()
        if center is None:
            return
        resolved_radius_mode = str(radius_mode or "none")
        resolved_processing_radius_px = self._resolved_processing_radius_px(
            current_base_layer,
            center,
            resolved_radius_mode,
            processing_radius_px,
        )
        request = {
            "base_layer": current_base_layer,
            "preview_size": int(self._preview_size()),
            **_radial_profile_request_params_t(
                algorithm_version=self.algorithm_version,
                backend=str(backend or default_radial_profile_backend_for_ui()),
                bin_width_px=float(bin_width_px),
                profile_smoothing_sigma_px=float(profile_smoothing_sigma_px),
                clip=float(clip),
                target_center_yx=(float(center[0]), float(center[1])),
                output_mode=str(output_mode or "radial_residual"),
                division_eps=division_eps,
                radius_mode=resolved_radius_mode,
                processing_radius_px=resolved_processing_radius_px,
                profile_masks=self._profile_masks_for(current_base_layer),
            ).to_payload(),
        }
        self._submit_request(request)

    def _profile_masks_for(self, layer):
        if not callable(self._mask_snapshot_getter):
            return ()
        try:
            snapshot = self._mask_snapshot_getter(layer)
        except Exception:
            return ()
        enabled_masks = getattr(snapshot, "enabled_masks", None)
        if callable(enabled_masks):
            try:
                return _radial_profile_masks_from_image_masks(tuple(enabled_masks()))
            except Exception:
                return ()
        masks = getattr(snapshot, "masks", ())
        enabled = []
        for mask in tuple(masks or ()):
            if not bool(getattr(mask, "enabled", False)):
                continue
            enabled.append(mask)
        return _radial_profile_masks_from_image_masks(tuple(enabled))

    @staticmethod
    def _resolved_processing_radius_px(
        layer,
        center_yx: tuple[float, float],
        radius_mode: str,
        processing_radius_px: float | None,
    ) -> float | None:
        if normalized_radial_profile_radius_mode(radius_mode) == "none":
            return None
        try:
            radius = float(processing_radius_px)
        except Exception:
            radius = 0.0
        if np.isfinite(radius) and radius > 0.0:
            return radius
        return radial_profile_panel_controller_t._default_processing_radius_px(
            layer,
            center_yx,
        )

    @staticmethod
    def _default_processing_radius_px(layer, center_yx: tuple[float, float]) -> float:
        try:
            shape = np.asarray(layer.data).shape
        except Exception:
            return 1.0
        if len(shape) < 2:
            return 1.0
        image_h = int(shape[-2])
        image_w = int(shape[-1])
        center_y = float(center_yx[0])
        center_x = float(center_yx[1])
        distances = (
            center_y,
            center_x,
            float(image_h - 1) - center_y,
            float(image_w - 1) - center_x,
        )
        finite_distances = [float(value) for value in distances if np.isfinite(value)]
        if not finite_distances:
            return 1.0
        return max(1.0, min(finite_distances))


def _radial_profile_masks_from_image_masks(masks) -> tuple[radial_profile_ellipse_mask_t, ...]:
    normalized: list[radial_profile_ellipse_mask_t] = []
    for mask in tuple(masks or ()):
        try:
            rp_mask = radial_profile_ellipse_mask_t(
                enabled=bool(getattr(mask, "enabled", False)),
                center_yx=tuple(getattr(mask, "center_yx")),
                radius_yx=tuple(getattr(mask, "radius_yx")),
                angle_deg=float(getattr(mask, "angle_deg", 0.0)),
            )
        except Exception:
            continue
        rp_mask = normalized_radial_profile_ellipse_mask(rp_mask)
        if rp_mask is not None:
            normalized.append(rp_mask)
    return tuple(normalized)


__all__ = [
    "radial_profile_panel_controller_t",
]
