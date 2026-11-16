# Copyright (c) 2026 Sattarov T.N.
# Licensed under the MIT License
from __future__ import annotations

from copy import deepcopy

from threei.ui.common.operation_manager import job_t, submit

from threei.processing import SRParams, normalized_sr_output_dtype
from threei.ui.super_resolution.reference_context import context_t
from threei.ui.super_resolution.panel_widgets import super_resolution_panel_widgets_t

class super_resolution_run_callbacks_t:
    def __init__ (
        self,
        *,
        on_result,
        on_error,
        sr_node,
    ):
        self._on_result = on_result
        self._on_error = on_error
        self._sr_node = sr_node

    def handle_result (self, task_result) -> None:
        self._on_result (task_result, self._sr_node)

    def handle_error (self, exc) -> None:
        self._on_error (exc, self._sr_node)


class super_resolution_run_controller_t:
    def __init__ (
        self,
        *,
        viewer,
        sr_manager,
        layer_selection_controller,
        widgets: super_resolution_panel_widgets_t,
        reference_context: context_t,
        normalize_var_to_err_policy,
        build_request,
        run_task,
        psf_inputs,
        image_masks_inputs,
        on_result,
        on_error,
    ):
        self._viewer = viewer
        self._sr_manager = sr_manager
        self._layer_selection_controller = layer_selection_controller
        self._widgets = widgets
        self._reference_context = reference_context
        self._normalize_var_to_err_policy = normalize_var_to_err_policy
        self._build_request = build_request
        self._run_task = run_task
        self._psf_inputs = psf_inputs
        self._image_masks_inputs = image_masks_inputs
        self._on_result = on_result
        self._on_error = on_error
        self._disposed = False

        self._widgets.run_button.clicked.connect (self.on_run_clicked)
        self._widgets.var_to_err_policy_combo.currentTextChanged.connect (
            self.on_var_to_err_policy_changed
        )
        self.sync_var_to_err_controls ()
        self._widgets.psf_spatial.toggled.connect(self.on_spatial_changed)
        self.on_spatial_changed()

    def current_var_to_err_policy (self) -> str:
        return self._normalize_var_to_err_policy (
            self._widgets.var_to_err_policy_combo.currentText ()
        )

    def sync_var_to_err_controls (self) -> None:
        self._widgets.var_to_err_floor_spin.setEnabled (
            self.current_var_to_err_policy () == "floor"
        )

    def on_var_to_err_policy_changed (self, *_args) -> None:
        if self._disposed:
            return
        self.sync_var_to_err_controls ()

    def on_spatial_changed(self, *_args):
        if not self._disposed:
            self._widgets.psf_spatial_controls.setEnabled(self._widgets.psf_spatial.isChecked())

    def _build_params (self) -> SRParams:
        return SRParams (
            mode = str(self._widgets.mode_combo.currentData()),
            unknown_band = self._widgets.unknown_band_edit.text().strip(),
            psf_iterations = self._widgets.psf_iterations.value(),
            psf_regularization = self._widgets.psf_regularization.value(),
            psf_solver = str(self._widgets.psf_solver.currentData()),
            psf_spatial = self._widgets.psf_spatial.isChecked(),
            psf_background_regularization = self._widgets.psf_background_regularization.value(),
            psf_protected_radius = self._widgets.psf_protected_radius.value(),
            psf_transition_width = self._widgets.psf_transition_width.value(),
            multiband_components = self._widgets.multiband_components.value(),
            multiband_link = self._widgets.multiband_link.value(),
            multiband_stationary = self._widgets.multiband_stationary.isChecked(),
            scale = int (self._widgets.scale_spin.value ()),
            roi_radius_lr = self._reference_context.roi_radius_lr,
            pixfrac = float (self._widgets.pixfrac_spin.value ()),
            ibp_iters = int (self._widgets.ibp_iters_spin.value ()),
            ibp_step = float (self._widgets.ibp_step_spin.value ()),
            output_mode = self._current_output_mode (),
            output_dtype = self._current_output_dtype (),
        )

    def _current_output_mode (self) -> str:
        return self._reference_context.output_mode

    def _current_output_dtype (self) -> str:
        combo = getattr (self._widgets, "output_dtype_combo", None)
        if combo is None:
            return normalized_sr_output_dtype (None)
        try:
            return normalized_sr_output_dtype (combo.currentData ())
        except Exception:
            return normalized_sr_output_dtype (combo.currentText ())

    def _current_backend (self) -> object:
        combo = self._widgets.backend_combo
        try:
            return combo.currentData ()
        except Exception:
            return combo.currentText ()

    def _selected_reference_layer (self, selected_layers):
        reference = self._reference_context.reference_layer
        return reference if reference in selected_layers else selected_layers [0]

    def on_run_clicked (self) -> None:
        if self._disposed:
            return
        active = getattr(getattr(getattr(self._viewer, "layers", None), "selection", None), "active", None)
        if getattr(active, "metadata", {}).get("session_recompute_unavailable"):
            self._on_error(RuntimeError("The saved algorithm is unavailable; select source layers to start a new reconstruction"))
            return

        selected_layers = self._layer_selection_controller.checked_fits_layers ()
        if len (selected_layers) < 2:
            self._on_error (RuntimeError ("Select at least 2 FITS image layers in Target MFSR list"))
            return

        reference_layer = self._selected_reference_layer (selected_layers)
        params = self._build_params ()

        try:
            if params.mode == 'multi_band' and not params.multiband_stationary:
                raise ValueError('Multi-band: select "Assume unchanged scene across selected exposures" before running')
            request = self._build_request (
                viewer = self._viewer,
                selected_layers = selected_layers,
                reference_layer = reference_layer,
                params = params,
                use_err = bool (self._widgets.use_err_checkbox.isChecked ()),
                use_dq = bool (self._widgets.use_dq_checkbox.isChecked ()),
                use_image_masks = self._widgets.use_image_masks_checkbox.isChecked(),
                image_masks_getter = self._image_masks_inputs.capture,
                err_floor = float (self._widgets.err_floor_spin.value ()),
                var_to_err_policy = self.current_var_to_err_policy (),
                var_to_err_floor = float (self._widgets.var_to_err_floor_spin.value ()),
                show_weight_layer = bool (self._widgets.show_weight_checkbox.isChecked ()),
                sr_backend = self._current_backend (),
            )
            if params.mode in ('single_band_psf', 'multi_band'):
                if request['skipped_layers']:
                    raise ValueError('PSF mode requires all selected frames: ' + '; '.join(request['skipped_layers']))
                payloads = self._psf_inputs.capture(selected_layers)
                from threei.source_file import file_stamp
                for spec, payload in zip(request['frame_specs'], payloads, strict=True):
                    spec['psf_input'] = payload
                    spec['psf_source_stamp'] = file_stamp(spec['fits_path'])
                request['psf_inputs'] = payloads
        except Exception as exc:
            self._on_error (exc)
            return

        sr_node = self._sr_manager.create_node (
            selected_layers = selected_layers,
            reference_layer = reference_layer,
            params = params,
        )
        sr_node.settings = {key: request[key] for key in (
            "use_err", "use_dq", "use_image_masks", "image_masks", "err_floor", "var_to_err_policy", "var_to_err_floor",
            "show_weight_layer", "sr_backend")}
        sr_node.settings["recommendation_mode"] = self._widgets.recommendation_mode.currentData()
        if params.mode == 'multi_band':
            sr_node.settings["coupling_profile"] = self._widgets.coupling_profile.currentData()
        if params.mode in ("single_band_psf", "multi_band"):
            sr_node.settings["psf_inputs"] = deepcopy(request["psf_inputs"])
        active = getattr(getattr(getattr(self._viewer, "layers", None), "selection", None), "active", None)
        keep_result = params.mode in ('single_band_psf', 'multi_band') and self._widgets.keep_result.isChecked()
        if keep_result:
            from uuid import uuid4
            penalty = f'λ={params.psf_regularization:g}'
            if params.psf_spatial:
                penalty += f'→{params.psf_background_regularization:g} R={params.psf_protected_radius:g} W={params.psf_transition_width:g}'
            request['output_name'] = f'Target {params.mode} x{params.scale} {penalty} [{str(uuid4())[:8]}]'
        request['replace_outputs'] = params.mode == 'multi_band' and not keep_result
        if not keep_result and active is not None and getattr(active, "metadata", {}).get("sr_role") == "hr_image":
            request["output_name"] = (active.metadata.get('sr_multiband_output_base', 'Target Multi-band')
                                      if params.mode == 'multi_band' else active.name)
        callbacks = super_resolution_run_callbacks_t (
            on_result = self._on_result,
            on_error = self._on_error,
            sr_node = sr_node,
        )

        self._widgets.run_button.setEnabled (False)
        status = f"Running {params.mode}: scale {params.scale}"
        if params.mode in ('single_band_psf', 'multi_band'):
            status += f", λ={params.psf_regularization:g}, cap={params.psf_iterations}"
        if params.psf_spatial:
            status += f', background λ={params.psf_background_regularization:g}, R={params.psf_protected_radius:g}, W={params.psf_transition_width:g}'
        if params.mode == 'multi_band':
            status += f", components={params.multiband_components}, coupling={params.multiband_link:g}"
        self._widgets.status.setText(status)

        resolved_task_fn = lambda: self._run_task (request, self._sr_manager.task_cache)
        submit(self._viewer, self._sr_manager.compute_manager, job_t(
            self._sr_manager.job_key, "Target MFSR", resolved_task_fn,
            callbacks.handle_result, callbacks.handle_error, modal=True,
        ))

    def cleanup (self) -> None:
        if self._disposed:
            return
        self._disposed = True
        try:
            self._widgets.psf_spatial.toggled.disconnect(self.on_spatial_changed)
            self._widgets.run_button.clicked.disconnect (self.on_run_clicked)
        except Exception:
            pass
        try:
            self._widgets.var_to_err_policy_combo.currentTextChanged.disconnect (
                self.on_var_to_err_policy_changed
            )
        except Exception:
            pass
