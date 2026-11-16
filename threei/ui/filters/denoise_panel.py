# Copyright (c) 2026 Sattarov T.N.
# Licensed under the MIT License
from __future__ import annotations

from dataclasses import dataclass, asdict

import numpy as np

from threei.ui.filters.denoise_widgets import denoise_panel_widgets_t
from threei.processing.denoise_wavelets import config_t, compute as compute_wavelets, background_sigma
from threei.ui.filters.denoise_diagnostics import diagnostic_layer_manager_t

from threei.processing.denoise import denoise_structures
from threei.processing.denoise import estimate_denoise_noise_sigma
from threei.ui.common.provenance import (
    PROVENANCE_KIND_DATA,
    provenance_pending_step_metadata,
    provenance_step_t,
)
from threei.ui.derived_image.panel import derived_image_panel_base_t
from threei.ui.derived_image.controller import derived_image_widget_controller_t


class denoise_widget_controller_t (derived_image_widget_controller_t):
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.diagnostic_layers = diagnostic_layer_manager_t(self.viewer, lambda: self.output_name)

    def cleanup(self):
        super().cleanup()
        self.diagnostic_layers.cleanup()

    def _after_output_layer_update(self, out_layer, result, mode):
        if mode == self.FULL_MODE:
            self.diagnostic_layers.sync(out_layer, result.get("denoise_diagnostics") or ())


    def compute_image (
        self,
        request,
        mode: str,
        source_data,
        work_data,
        preview_window,
    ):
        params = _denoise_request_params_t.from_request (request)
        if params.algorithm_version not in (1, 2, 3):
            raise ValueError("Unsupported denoise algorithm version")
        compute_method = params.method

        full_source = params.algorithm_version >= 2 or params.method in ("starlet", "bayes")
        source_sigma = params.noise_sigma
        if source_sigma is None and full_source and params.method != "starlet":
            source_sigma = background_sigma(source_data, params.wavelets.background) if params.wavelets.background else estimate_denoise_noise_sigma(source_data)
        active_work_data = source_data if full_source else work_data
        active_window = preview_window
        display_window = preview_window
        if not full_source and self._is_windowed_mode (mode) and preview_window is not None:
            active_window = self._expanded_window (
                preview_window,
                source_data.shape,
                self._window_halo_for (params),
            )
            y0, y1, x0, x1 = active_window
            active_work_data = source_data [y0:y1, x0:x1]
        wavelet_result = None
        if params.method in ("starlet", "bayes"):
            # Automatic Starlet noise is measured per scale, not inferred from
            # the scalar wavelet estimate used by NLM/TV and BayesShrink.
            wavelet_sigma = params.noise_sigma if params.method == "starlet" else source_sigma
            wavelet_result = compute_wavelets(source_data, params.method, params.wavelets, wavelet_sigma)
            image = wavelet_result.image
        else:
            image = denoise_structures (
                active_work_data,
                compute_method,
                nlm_h_factor = params.nlm_h_factor,
                tv_weight = params.tv_weight,
                patch_size = params.patch_size,
                patch_distance = params.patch_distance,
                noise_sigma = source_sigma,
                tv_weight_units = params.tv_weight_units,
            )
        if (
            not full_source
            and self._is_windowed_mode (mode)
            and active_window is not None
            and display_window is not None
            and active_window != display_window
        ):
            image = self._crop_windowed_result (image, active_window, display_window)
        if full_source and self._is_windowed_mode(mode) and display_window is not None:
            y0, y1, x0, x1 = display_window
            image = image[y0:y1, x0:x1].copy()
        result = {
            "image": image,
            "denoise_method": params.method,
            "metadata": provenance_pending_step_metadata (
                provenance_step_t (
                    PROVENANCE_KIND_DATA,
                    stage = "denoise",
                    method = str (params.method),
                    summary = f"Denoise {str (params.method)}",
                    params = {
                        "method": str (params.method),
                        "algorithm_version": params.algorithm_version,
                        "tv_weight_units": params.tv_weight_units,
                        "noise_sigma": params.noise_sigma,
                        "wavelets": asdict(params.wavelets),
                        "nlm_h_factor": float (params.nlm_h_factor),
                        "tv_weight": float (params.tv_weight),
                        "patch_size": int (params.patch_size),
                        "patch_distance": int (params.patch_distance),
                    },
                )
            ),
        }
        if source_sigma is not None:
            result["metadata"].update({
                "pipeline_denoise_noise_sigma": float(source_sigma),
                "pipeline_denoise_noise_scope": "manual" if params.noise_sigma is not None else "full_source",
                "pipeline_denoise_tv_weight_effective": float(
                    params.tv_weight * source_sigma if params.tv_weight_units == "noise_sigma" else params.tv_weight),
            })
        if params.wavelets.background and params.noise_sigma is None:
            result["metadata"]["pipeline_denoise_noise_scope"] = "background"
        if wavelet_result is not None:
            result["metadata"].pop("pipeline_denoise_tv_weight_effective", None)
            if params.method == "starlet" and params.noise_sigma is None:
                result["metadata"]["pipeline_denoise_noise_scope"] = "background" if params.wavelets.background else "full_source_scales"
            result["metadata"]["pipeline_denoise_wavelet_model"] = "starlet_b3_atrous_generation1" if params.method == "starlet" else "bayesshrink_db2"
            result["metadata"]["pipeline_denoise_boundary_mode"] = "reflect" if params.method == "starlet" else "symmetric"
            result["metadata"]["pipeline_denoise_threshold_mode"] = "soft"
            result["metadata"]["pipeline_denoise_scale_sigmas"] = wavelet_result.scale_sigmas
            result["metadata"]["pipeline_denoise_scale_noise_policy"] = (
                "manual_white_noise_interior_gains" if params.noise_sigma is not None
                else "background_scale_mad" if params.wavelets.background else "full_source_scale_mad"
            ) if params.method == "starlet" else "scalar_white_noise"
        if mode == self.FULL_MODE and params.wavelets.diagnostics:
            source = np.asarray(source_data)
            layers = [("source", source.copy()), ("removed", source - image)]
            if wavelet_result is not None:
                layers.extend((f"scale {i+1}", detail) for i, detail in enumerate(wavelet_result.details))
                if wavelet_result.coarse is not None:
                    layers.append(("coarse", wavelet_result.coarse))
            result["denoise_diagnostics"] = tuple(layers)
        return result

    def _is_windowed_mode (self, mode: str) -> bool:
        return str (mode) in {self.PREVIEW_MODE, self.ROI_MODE}

    def _window_halo_for (self, params: "_denoise_request_params_t") -> int:
        return int (max (1, params.patch_distance) + max (1, params.patch_size))

    def _expanded_window (self, window, shape, halo: int):
        if window is None or len (shape) < 2:
            return window
        y0, y1, x0, x1 = [int (value) for value in window]
        image_h = int (shape [0])
        image_w = int (shape [1])
        return (
            max (0, y0 - int (halo)),
            min (image_h, y1 + int (halo)),
            max (0, x0 - int (halo)),
            min (image_w, x1 + int (halo)),
        )

    def _crop_windowed_result (self, image, active_window, display_window):
        active_y0, _active_y1, active_x0, _active_x1 = active_window
        display_y0, display_y1, display_x0, display_x1 = display_window
        y0 = int (display_y0) - int (active_y0)
        y1 = int (display_y1) - int (active_y0)
        x0 = int (display_x0) - int (active_x0)
        x1 = int (display_x1) - int (active_x0)
        return image [y0:y1, x0:x1]


@dataclass (slots = True, frozen = True)
class _denoise_request_params_t:
    method: str
    nlm_h_factor: float
    tv_weight: float
    patch_size: int
    patch_distance: int
    tv_weight_units: str = "absolute"
    algorithm_version: int = 1
    noise_sigma: float | None = None
    wavelets: config_t = config_t()

    @classmethod
    def from_request (cls, request) -> "_denoise_request_params_t":
        return cls (
            method = str (request ["method"]),
            nlm_h_factor = float (request ["nlm_h_factor"]),
            tv_weight = float (request ["tv_weight"]),
            patch_size = int (request ["patch_size"]),
            patch_distance = int (request ["patch_distance"]),
            tv_weight_units = str(request.get("tv_weight_units", "absolute")),
            algorithm_version = int(request.get("algorithm_version", 1)),
            noise_sigma = request.get("noise_sigma"),
            wavelets = config_t(**{
                **request.get("wavelets", {}),
                "scale_factors": tuple(request.get("wavelets", {}).get("scale_factors", (1.,)*6)),
                "background": tuple(tuple(v) for v in request.get("wavelets", {}).get("background", ())),
            }),
        )

    def to_payload (self) -> dict:
        return {
            "method": str (self.method),
            "nlm_h_factor": float (self.nlm_h_factor),
            "tv_weight": float (self.tv_weight),
            "patch_size": int (self.patch_size),
            "patch_distance": int (self.patch_distance),
            "tv_weight_units": self.tv_weight_units,
            "algorithm_version": self.algorithm_version,
            "noise_sigma": self.noise_sigma,
            "wavelets": asdict(self.wavelets),
        }


class denoise_panel_controller_t:
    def __init__ (self, *, submit_with_preview_size):
        self._submit_with_preview_size = submit_with_preview_size
        self._widget = None
        self.algorithm_version = 3

    def create_widget (self):
        self._widget = denoise_panel_widgets_t.create (self.on_widget_changed)
        self._widget._pipeline_panel_controller = self
        for name in ("tv_weight", "noise_sigma"):
            getattr(self._widget, name).native.setDecimals(12)
        self._widget.tv_weight.tooltip = "Relative: weight = strength x source noise sigma. Absolute: weight in image units."
        self._widget.method.tooltip = "Combined modes run in the displayed order. Preview uses the selected method."
        self._widget.noise_mode.tooltip = "Automatic wavelet sigma assumes white noise and may underestimate correlated MFSR noise."
        self._widget.background_regions.tooltip = "y0,y1,x0,x1; ... in source pixels (upper bounds excluded). Empty/too-small regions are rejected."
        self._widget.scale_factors.tooltip = "One multiplier per active Starlet scale, finest first; zero preserves that scale."
        self._widget.noise_sigma.tooltip = "Manual noise sigma in source data units; used for both NLM and relative TV."
        self._widget.additional_modes.tooltip = "Show experimental combinations. Select NLM or TV before hiding them."
        self._sync_method_choices(False, self._widget.method.value)
        self._update_controls(self._widget.method.value, self._widget.noise_mode.value)
        return self._widget

    def on_widget_changed (
        self,
        method = "nlm",
        additional_modes = False,
        noise_mode = "auto",
        noise_sigma = 0.0,
        nlm_h_factor = 0.7,
        tv_weight_units = "noise_sigma",
        tv_weight = 0.02,
        patch_size = 5,
        patch_distance = 6,
        levels = 3,
        starlet_threshold = 3.0,
        scale_factors = "1,1,1,1,1,1",
        bayes_strength = 1.0,
        background_regions = "",
        show_diagnostics = False,
    ):
        self._sync_method_choices(bool(additional_modes), str(method))
        self._update_controls(str(method), str(noise_mode))
        regions = ()
        if noise_mode == "background":
            try:
                regions = tuple(tuple(int(v.strip()) for v in row.split(","))
                                for row in background_regions.split(";") if row.strip())
            except ValueError as exc:
                raise ValueError("Background bounds require y0,y1,x0,x1; ...") from exc
            if not regions or any(len(region) != 4 for region in regions):
                raise ValueError("Select background rectangles as y0,y1,x0,x1; ...")
        factors = tuple(float(v.strip()) for v in scale_factors.split(",") if v.strip())
        if method in ("starlet", "bayes") or regions or show_diagnostics:
            self.algorithm_version = 3
        self._submit_with_preview_size (_denoise_request_params_t (
            method = str (method),
            nlm_h_factor = float (nlm_h_factor),
            tv_weight = float (tv_weight),
            patch_size = int (patch_size),
            patch_distance = int (patch_distance),
            tv_weight_units = str(tv_weight_units),
            algorithm_version = self.algorithm_version,
            noise_sigma = float(noise_sigma) if noise_mode == "manual" else None,
            wavelets = config_t(int(levels), float(starlet_threshold), factors, float(bayes_strength), regions, bool(show_diagnostics)),
        ))


    def _sync_method_choices(self, additional_modes, method):
        if self._widget is None:
            return
        combined = method in ("nlm+tv", "tv+nlm", "starlet", "bayes")
        show_additional = additional_modes or combined
        choices = [("NLM", "nlm"), ("TV", "tv")]
        if show_additional:
            choices.extend([
                ("NLM then TV (experimental)", "nlm+tv"),
                ("TV then NLM (experimental)", "tv+nlm"),
                ("Starlet (experimental)", "starlet"),
                ("Wavelet / BayesShrink (experimental)", "bayes"),
            ])
        with self._widget.changed.blocked():
            self._widget.additional_modes.value = show_additional
            self._widget.method.choices = choices
            self._widget.method.value = method
        self._widget.additional_modes.enabled = not combined

    def _update_controls(self, method, noise_mode):
        if self._widget is None:
            return
        self._widget.noise_sigma.enabled = noise_mode == "manual"
        self._widget.background_regions.enabled = noise_mode == "background"
        self._widget.levels.enabled = method in ("starlet", "bayes")
        self._widget.starlet_threshold.enabled = method == "starlet"
        self._widget.scale_factors.enabled = method == "starlet"
        self._widget.bayes_strength.enabled = method == "bayes"
        use_nlm = "nlm" in method
        use_tv = "tv" in method
        for name in ("nlm_h_factor", "patch_size", "patch_distance"):
            getattr(self._widget, name).enabled = use_nlm
        self._widget.tv_weight.enabled = use_tv
        self._widget.tv_weight_units.enabled = use_tv


class denoise_filter_panel_t (derived_image_panel_base_t):
    controller_cls = denoise_widget_controller_t
    output_suffix = "denoise structures"

    def build_widget (self):
        panel_controller = denoise_panel_controller_t (
            submit_with_preview_size = self.submit_with_preview_size,
        )
        return panel_controller.create_widget ()
