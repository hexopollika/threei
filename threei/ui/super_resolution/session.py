"""Portable reconstruction recipes and editable MFSR panel state."""

from __future__ import annotations

from dataclasses import asdict
from copy import deepcopy
from threei.ui.super_resolution.psf_inputs import rebind, validate_sources
from threei.processing import SRParams
from threei.ui.super_resolution.recommendations import coupling_choice, coupling_available
from threei.processing.sr_modes import AVAILABLE_MODES
from threei.ui.common.node_models import super_resolution_node_t
from napari.utils.notifications import show_warning

PARAM_CONTROLS = {
    "scale": "scale_spin",
    "roi_radius_lr": "roi_spin",
    "pixfrac": "pixfrac_spin",
    "ibp_iters": "ibp_iters_spin",
    "ibp_step": "ibp_step_spin",
}
COMBO_CONTROLS = {
    "output_mode": "output_mode_combo",
    "output_dtype": "output_dtype_combo",
    "sr_backend": "backend_combo",
    "var_to_err_policy": "var_to_err_policy_combo",
}
NUMBER_CONTROLS = {
    "err_floor": "err_floor_spin",
    "var_to_err_floor": "var_to_err_floor_spin",
}
CHECK_CONTROLS = {
    "use_err": "use_err_checkbox",
    "use_dq": "use_dq_checkbox",
    "use_image_masks": "use_image_masks_checkbox",
    "show_weight_layer": "show_weight_checkbox",
}


def algorithm_version(mode: str, use_image_masks: bool = False) -> int:
    if use_image_masks:
        return 10 if mode == "multi_band" else 9 if mode == "single_band_psf" else 8
    return 7 if mode == 'multi_band' else 6 if mode == 'single_band_psf' else 2


def current_settings(panel):
    ui = panel.ui
    values = {key: getattr(ui, attr).value() for key, attr in NUMBER_CONTROLS.items()}
    values.update(
        {key: getattr(ui, attr).isChecked() for key, attr in CHECK_CONTROLS.items()}
    )
    values["recommendation_mode"] = ui.recommendation_mode.currentData()
    values["coupling_profile"] = ui.coupling_profile.currentData()
    values["sr_backend"] = panel.run_controller._current_backend()
    values["var_to_err_policy"] = panel.run_controller.current_var_to_err_policy()
    return values


def apply_controls(panel, params, settings):
    with panel.recommendations.restoring():
        _apply_controls(panel, params, settings)


def _apply_controls(panel, params, settings):
    mode = settings.get('recommendation_mode', 'manual')
    if mode not in ('auto', 'manual'):
        raise ValueError('Saved recommendation mode is unavailable')
    panel.ui.recommendation_mode.setCurrentIndex(panel.ui.recommendation_mode.findData(mode))
    panel.ui.multiband_components.setValue(params.get('multiband_components', 1))
    link = params.get('multiband_link', 0.003)
    panel.ui.multiband_link.setValue(link)
    profile = settings.get('coupling_profile', coupling_choice(link)) if 'multiband_link' in params else coupling_choice(link)
    if not coupling_available(profile, link):
        raise ValueError('Saved coupling profile does not match its numerical value')
    panel.ui.coupling_profile.setCurrentIndex(panel.ui.coupling_profile.findData(profile))
    panel.ui.multiband_stationary.setChecked(params.get('multiband_stationary', False))
    panel.ui.unknown_band_edit.setText(str(params.get("unknown_band", "")))
    panel.ui.psf_iterations.setValue(params.get("psf_iterations", 60))
    panel.ui.psf_regularization.setValue(params.get("psf_regularization", 0.01))
    panel.ui.psf_spatial.setChecked(params.get("psf_spatial", False))
    for key, default in (("psf_background_regularization", .03), ("psf_protected_radius", 64.), ("psf_transition_width", 32.)):
        getattr(panel.ui, key).setValue(params.get(key, default))
    solver_index = panel.ui.psf_solver.findData(params.get('psf_solver', 'cg'))
    if solver_index < 0:
        raise ValueError('Saved PSF solver is unavailable')
    panel.ui.psf_solver.setCurrentIndex(solver_index)
    for key, attr in PARAM_CONTROLS.items():
        if key == "roi_radius_lr":
            panel.reference_context.set_roi_radius_lr (params[key])
        else:
            getattr(panel.ui, attr).setValue(params[key])
    for key, attr in COMBO_CONTROLS.items():
        value = params.get(key, settings.get(key))
        combo = getattr(panel.ui, attr)
        index = combo.findData(value)
        if index < 0:
            index = combo.findText(str(value))
        if index < 0:
            raise ValueError(f"MFSR setting is unavailable: {key}={value}")
        if key == "output_mode":
            panel.reference_context.set_output_mode (combo.itemData (index))
        else:
            combo.setCurrentIndex(index)
    for key, attr in NUMBER_CONTROLS.items():
        getattr(panel.ui, attr).setValue(settings[key])
    for key, attr in CHECK_CONTROLS.items():
        getattr(panel.ui, attr).setChecked(settings.get(key, False) if key == "use_image_masks" else settings[key])


def apply_recipe(panel, params, settings, inputs, reference):
    with panel.recommendations.restoring():
        panel.mode_controller.activate(params.get("mode", "classic"))
        apply_controls(panel, params, settings)
        panel.layer_selection_controller.restore_selection(inputs, reference)
        panel.psf_inputs.restore_recipe(inputs, settings.get("psf_inputs"))
        panel.image_masks_inputs.restore_recipe(inputs, settings.get("image_masks") if settings.get("use_image_masks", False) else None)


def recipe_parameters(params: SRParams) -> dict:
    values = asdict(params)
    if params.mode != 'multi_band':
        for key in ('multiband_components', 'multiband_link', 'multiband_stationary'):
            values.pop(key)
    if params.mode not in ('single_band_psf', 'multi_band'):
        values.pop('psf_solver')
        values.pop('psf_iterations')
        values.pop('psf_regularization')
        for key in ('psf_spatial', 'psf_background_regularization', 'psf_protected_radius', 'psf_transition_width'):
            values.pop(key)
    return values


def snapshot(panel, ids):
    by_runtime = {str(id(layer)): layer for layer in panel.viewer.layers}
    records = list(getattr(panel, "session_unavailable", []))
    for node in panel.sr_manager.nodes_by_id.values():
        outputs = {
            ids[id(by_runtime[key])]: role
            for key, role in node.result_role_by_layer_id.items()
            if key in by_runtime
            and by_runtime[key].metadata.get("sr_node_id") == node.node_id
        }
        if not outputs:
            continue
        if any(key not in by_runtime for key in node.input_layer_ids):
            raise ValueError(
                "MFSR source layers were removed; restore them before saving a resumable session"
            )
        records.append(
            {
                "id": node.node_id,
                "algorithm_version": algorithm_version(node.params.mode, node.settings.get("use_image_masks", False)),
                "inputs": [ids[id(by_runtime[key])] for key in node.input_layer_ids],
                "reference": ids[id(by_runtime[node.reference_layer_id])],
                "outputs": outputs,
                "params": recipe_parameters(node.params),
                "settings": dict(node.settings) or current_settings(panel),
            }
        )
    inputs = panel.layer_selection_controller.checked_fits_layers()
    reference = (
        panel.run_controller._selected_reference_layer(inputs) if inputs else None
    )
    params = panel.run_controller._build_params()
    panel_state = getattr(panel, "session_unavailable_panel", None) or {
        "algorithm_version": algorithm_version(params.mode, panel.ui.use_image_masks_checkbox.isChecked()),
        "inputs": [ids[id(layer)] for layer in inputs],
        "reference": ids[id(reference)] if reference is not None else None,
        "params": recipe_parameters(params),
        "settings": current_settings(panel),
        "mode_states": panel.mode_controller.snapshot(),
    }
    if panel_state["settings"].get("use_image_masks", False):
        panel_state["settings"]["image_masks"] = (panel.image_masks_inputs.snapshot_recipe(inputs)
            or [panel.image_masks_inputs.capture(layer) for layer in inputs])
    kernels = panel.psf_inputs.snapshot_recipe(inputs)
    if kernels is not None and panel_state['params'].get('mode') in ('single_band_psf', 'multi_band'):
        panel_state['settings']['psf_inputs'] = kernels
    return {"nodes": records, "panel": panel_state}


def recipe_available(panel, record):
    from threei.image_exclusion import from_payload
    settings = record.get("settings", {})
    if type(settings.get("use_image_masks", False)) is not bool:
        return False
    payloads = settings.get("image_masks")
    if settings.get("use_image_masks", False) and "outputs" in record:
        if not isinstance(payloads, list) or len(payloads) != len(record["inputs"]):
            return False
    if payloads is not None:
        try:
            for payload in payloads:
                from_payload(payload)
        except (ValueError, TypeError, KeyError):
            return False
    profile = record.get('settings', {}).get('coupling_profile')
    if profile is not None:
        if profile not in ('off', 'weak', 'moderate', 'strong', 'custom'):
            return False
        if record['params'].get('mode') == 'multi_band' and not coupling_available(profile, record['params'].get('multiband_link')):
            return False
    if record.get('settings', {}).get('recommendation_mode', 'manual') not in ('auto', 'manual'):
        return False
    if record.get("algorithm_version", 1) not in (1, 2, 3, 4, 5, 6, 7, 8, 9, 10):
        return False
    if record['params'].get('mode') == 'multi_band':
        if record.get('algorithm_version') not in (5, 7, 10):
            return False
        params = record['params']
        import math
        if (params.get('multiband_components') not in (1, 2)
                or not isinstance(params.get('multiband_link'), (int, float))
                or not math.isfinite(params['multiband_link']) or params['multiband_link'] < 0
                or type(params.get('multiband_stationary')) is not bool):
            return False
    elif record.get('algorithm_version') in (5, 7, 10):
        return False
    if record.get("algorithm_version") in (4, 6, 9) and record["params"].get("mode") != "single_band_psf":
        return False
    if record["params"].get("mode", "classic") not in AVAILABLE_MODES:
        return False
    if record['params'].get('mode') in ('single_band_psf', 'multi_band'):
        method = record['params'].get('psf_solver', 'cg')
        if method not in ('cg', 'amg'):
            return False
        if 'outputs' in record:
            version = record.get('algorithm_version')
            if version == 3 and method != 'cg':
                return False
            if version in (4, 5, 6, 7, 9, 10) and 'psf_solver' not in record['params']:
                return False
            if version not in (3, 4, 5, 6, 7, 9, 10):
                return False
    version = record.get('algorithm_version', 1)
    params = record['params']
    spatial_keys = ('psf_spatial', 'psf_background_regularization', 'psf_protected_radius', 'psf_transition_width')
    if bool(settings.get("use_image_masks", False)) != (version in (8, 9, 10)):
        return False
    if version == 8 and params.get("mode") in ("single_band_psf", "multi_band"):
        return False
    if version in (6, 7, 9, 10):
        if any(key not in params for key in spatial_keys) or type(params['psf_spatial']) is not bool:
            return False
        import math
        for key in spatial_keys[1:]:
            if type(params[key]) not in (int, float) or not math.isfinite(params[key]):
                return False
        if params['psf_background_regularization'] <= 0 or params['psf_protected_radius'] < 0 or params['psf_transition_width'] <= 0:
            return False
        if params['psf_spatial'] and params['psf_background_regularization'] < params['psf_regularization']:
            return False
    elif params.get('psf_spatial', False):
        return False
    for key, attr in COMBO_CONTROLS.items():
        value = record["params"].get(key, record["settings"].get(key))
        combo = getattr(panel.ui, attr)
        if combo.findData(value) < 0 and combo.findText(str(value)) < 0:
            return False
    return True


def clear(panel):
    panel.comparison.reset()
    panel.sr_manager.compute_manager.invalidate(panel.sr_manager.job_key)
    panel.sr_manager.nodes_by_id.clear()
    panel.sr_manager.latest_node_id = None
    panel.sr_manager.task_cache.clear()
    panel.psf_inputs.clear_recipe()
    panel.image_masks_inputs.clear_recipe()
    panel.session_unavailable = []
    panel.session_unavailable_panel = None
    panel.ui.panel.setEnabled(True)


def restore_panel(panel, ui, layers):
    states = ui.get("mode_states", {})
    valid_states = isinstance(states, dict) and all(
        mode in AVAILABLE_MODES and isinstance(record, dict)
        and isinstance(record.get("params"), dict)
        and isinstance(record.get("settings"), dict)
        and record["params"].get("mode") == mode
        and set(PARAM_CONTROLS).issubset(record["params"])
        and set(NUMBER_CONTROLS).union(set(CHECK_CONTROLS)-{"use_image_masks"}).issubset(record["settings"])
        and recipe_available(panel, record)
        for mode, record in states.items()
    )
    if not valid_states or not recipe_available(panel, ui):
        panel.session_unavailable_panel = ui
        panel.ui.panel.setEnabled(False)
        show_warning(
            "Saved MFSR settings are unavailable. Images and recipes are preserved; the MFSR panel is disabled."
        )
        return
    panel.session_unavailable_panel = None
    panel.ui.panel.setEnabled(True)
    settings = deepcopy(ui["settings"])
    apply_recipe(
        panel,
        ui["params"],
        settings,
        [layers[key] for key in ui["inputs"]],
        layers.get(ui["reference"]),
    )
    panel.mode_controller.restore_bank(ui.get("mode_states", {}))


def restore(panel, state, layers, checkpoint=None):
    panel.session_unavailable = []
    for record in state.get("nodes", []):
        if checkpoint is not None:
            checkpoint("Restoring MFSR recipes…")
        if not recipe_available(panel, record):
            panel.session_unavailable.append(record)
            for key in record["outputs"]:
                layers[key].metadata["session_recompute_unavailable"] = True
            show_warning(
                "Saved MFSR recipe is unavailable; its images remain viewable and its recipe is preserved."
            )
            continue
        settings = deepcopy(record["settings"])
        node = super_resolution_node_t(
            record["id"],
            input_layer_ids=[str(id(layers[key])) for key in record["inputs"]],
            reference_layer_id=str(id(layers[record["reference"]])),
            params=SRParams(**record["params"]),
            settings=settings,
        )
        panel.sr_manager.nodes_by_id[node.node_id] = node
        panel.sr_manager.latest_node_id = node.node_id
        for key, role in record["outputs"].items():
            layer = layers[key]
            layer.metadata.pop("session_recompute_unavailable", None)
            layer.metadata["sr_node_id"] = node.node_id
            panel.sr_manager.register_result_layer(node, layer, role)
    restore_panel(panel, state["panel"], layers)


def validate_recipes(state):
    from threei.ui.super_resolution.psf_inputs import validate
    for record in state['nodes'] + [state['panel']]:
        if record.get('algorithm_version') in (8, 9, 10):
            from threei.image_exclusion import from_payload
            payloads = record['settings'].get('image_masks')
            if not record['settings'].get('use_image_masks', False):
                raise ValueError('Mask-enabled recipe lacks its mask policy')
            if payloads is not None:
                if not isinstance(payloads, list) or len(payloads) != len(record['inputs']):
                    raise ValueError('Invalid MFSR image mask source bindings')
                for payload in payloads:
                    from_payload(payload)
            elif 'outputs' in record:
                raise ValueError('Mask-enabled result lacks source mask snapshots')
        if record.get('algorithm_version', 3) not in (3, 4, 5, 6, 7, 9, 10) or record['params'].get('mode') not in ('single_band_psf', 'multi_band'):
            continue
        payloads = record['settings'].get('psf_inputs')
        if 'outputs' in record or payloads is not None:
            validate(record['inputs'], payloads)


def validate_saved_sources(state, layers):
    for record in state['nodes'] + [state['panel']]:
        payloads = record['settings'].get('psf_inputs')
        if payloads is not None and record.get('algorithm_version', 3) in (3, 4, 5, 6, 7, 9, 10):
            validate_sources([layers[key] for key in record['inputs']], payloads)


def rebind_sources(state, layers):
    """Archive extraction only; rollback retains original revision bindings."""
    for record in state['nodes'] + [state['panel']]:
        payloads = record['settings'].get('psf_inputs')
        if payloads is not None and record.get('algorithm_version', 3) in (3, 4, 5, 6, 7, 9, 10):
            record['settings']['psf_inputs'] = rebind([layers[key] for key in record['inputs']], payloads)
            for output in record.get('outputs', {}):
                layer = layers[output]
                if layer.metadata.get('sr_psf_inputs'):
                    payloads = record['settings']['psf_inputs']
                    if record['params'].get('mode') == 'multi_band':
                        source_keys = {(spec['fits_path'], spec['fits_hdu_index'])
                                       for spec in layer.metadata['sr_source_frames']}
                        payloads = [value for key, value in zip(record['inputs'], payloads, strict=True)
                                    if (layers[key].metadata['fits_path'], layers[key].metadata['fits_hdu_index']) in source_keys]
                    layer.metadata['sr_psf_inputs'] = deepcopy(payloads)
                context = layer.metadata.get('sr_multiband_context_sources')
                if context is not None:
                    stamps = {(layers[key].metadata['fits_path'], layers[key].metadata['fits_hdu_index']): value['source_stamp']
                              for key, value in zip(record['inputs'], record['settings']['psf_inputs'], strict=True)}
                    for spec in context:
                        spec['psf_source_stamp'] = list(stamps[spec['fits_path'], spec['fits_hdu_index']])
