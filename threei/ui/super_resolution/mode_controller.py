"""Per-mode editable controls; switching never launches a calculation."""
from __future__ import annotations
from copy import deepcopy
from dataclasses import asdict
from threei.processing.sr_modes import AVAILABLE_MODES, validate_mode
from threei.ui.super_resolution.session import algorithm_version

class mode_controller_t:
    def __init__(self, panel):
        self._disposed = False
        self._panel = panel
        self._mode = "classic"
        self._states = {}
        self._defaults = self._capture()
        panel.ui.mode_combo.currentIndexChanged.connect(self._changed)

    def _capture(self):
        from threei.ui.super_resolution.session import current_settings
        params = asdict(self._panel.run_controller._build_params())
        params["mode"] = self._mode
        return {"algorithm_version": algorithm_version(self._mode, self._panel.ui.use_image_masks_checkbox.isChecked()),
                "params": params, "settings": current_settings(self._panel)}

    def _changed(self, _index):
        from threei.ui.super_resolution.session import apply_controls
        mode = str(self._panel.ui.mode_combo.currentData())
        if mode not in AVAILABLE_MODES:
            self.activate(self._mode)
            return
        if mode != self._mode:
            self._states[self._mode] = self._capture()
            self._mode = mode
            state = deepcopy(self._states.get(mode, self._defaults))
            with self._panel.recommendations.restoring():
                apply_controls(self._panel, state["params"], state["settings"])
            if mode not in self._states:
                self._panel.recommendations.start_auto()
        visible = mode in ("single_band", "single_band_psf")
        psf = mode in ("single_band_psf", "multi_band")
        self._panel.ui.psf_controls.setVisible(psf)
        self._panel.ui.multiband_controls.setVisible(mode == "multi_band")
        for widget in (self._panel.ui.backend_combo, self._panel.ui.pixfrac_spin,
                       self._panel.ui.ibp_iters_spin, self._panel.ui.ibp_step_spin):
            widget.setEnabled(not psf)
        self._panel.ui.unknown_band_label.setVisible(visible)
        self._panel.ui.unknown_band_edit.setVisible(visible)

    def activate(self, mode):
        validate_mode(mode)
        combo = self._panel.ui.mode_combo
        combo.setCurrentIndex(combo.findData(mode))

    def snapshot(self):
        self._states[self._mode] = self._capture()
        return deepcopy(self._states)

    def restore_bank(self, states):
        self._states = deepcopy(states)

    def cleanup(self):
        if self._disposed:
            return
        self._disposed = True
        self._panel.ui.mode_combo.currentIndexChanged.disconnect(self._changed)
