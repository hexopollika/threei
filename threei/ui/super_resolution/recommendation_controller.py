"""Editable Auto/Manual starting profiles; no computation or FITS reads."""
from contextlib import contextmanager

from qtpy.QtCore import QSignalBlocker

from threei.ui.super_resolution.recommendations import band_hint, starting_profile, profile_t, coupling_value
from threei.ui.super_resolution.layer_selection_controller import super_resolution_layer_selection_controller_t
from threei.ui.super_resolution.panel_widgets import super_resolution_panel_widgets_t


class controller_t:
    def __init__(self, ui: super_resolution_panel_widgets_t, selection: super_resolution_layer_selection_controller_t):
        self.ui = ui
        self.selection = selection
        self._disposed = False
        self._restoring = 0
        self._applying = False
        self._context: tuple[str, tuple[str | None, ...]] | None = None
        self._profile: profile_t | None = None
        self._controls = tuple(getattr(ui, name) for name in (
            'scale_spin', 'pixfrac_spin', 'ibp_iters_spin', 'ibp_step_spin',
            'psf_iterations', 'psf_regularization', 'multiband_components'))
        for control in self._controls:
            control.valueChanged.connect(self._edited)
        ui.recommendation_mode.currentIndexChanged.connect(self._mode_changed)
        ui.recommendation_mode.activated.connect(self._mode_changed)
        ui.coupling_profile.currentIndexChanged.connect(self._coupling_changed)
        ui.multiband_link.valueChanged.connect(self._link_edited)
        ui.unknown_band_edit.textChanged.connect(self.refresh)
        selection.add_selection_changed_callback(self.refresh)
        self.refresh()

    @contextmanager
    def restoring(self):
        self._restoring += 1
        try:
            yield
        finally:
            self._restoring -= 1
            if not self._restoring:
                self.refresh(apply=False)

    def refresh(self, *_args, apply: bool = True):
        if self._disposed or self._restoring:
            return
        mode = str(self.ui.mode_combo.currentData())
        bands = tuple(band_hint(layer.metadata) for layer in self.selection.checked_fits_layers())
        if mode == 'single_band_psf' and self.ui.unknown_band_edit.text().strip():
            identity = self.ui.unknown_band_edit.text().strip()
            bands = tuple(band or identity for band in bands)
        context = mode, bands
        changed = context != self._context
        self._context = context
        self._profile = starting_profile(mode, bands)
        self._show()
        if changed and apply and self.ui.recommendation_mode.currentData() == 'auto':
            self._apply()

    def _show(self):
        prefix = 'Auto. ' if self.ui.recommendation_mode.currentData() == 'auto' else 'Manual; current values retained. '
        text = (self._profile.explanation if self._profile is not None else
                'Select at least two source frames for a starting profile.')
        self.ui.recommendation_label.setText(prefix+text)

    def _apply(self):
        if self._profile is None:
            return
        self._applying = True
        try:
            for name, value in self._profile.values:
                getattr(self.ui, name).setValue(value)
        finally:
            self._applying = False

    def start_auto(self):
        if self._disposed or self._restoring:
            return
        blocker = QSignalBlocker(self.ui.recommendation_mode)
        self.ui.recommendation_mode.setCurrentIndex(self.ui.recommendation_mode.findData('auto'))
        del blocker
        self.refresh(apply=False)
        self._apply()

    def _coupling_changed(self, *_args):
        if self._disposed or self._restoring or self._applying:
            return
        value = coupling_value(str(self.ui.coupling_profile.currentData()))
        if value is not None:
            self._applying = True
            try:
                self.ui.multiband_link.setValue(value)
            finally:
                self._applying = False
        self._show()

    def _link_edited(self, *_args):
        if self._disposed or self._restoring or self._applying:
            return
        blocker = QSignalBlocker(self.ui.coupling_profile)
        self.ui.coupling_profile.setCurrentIndex(self.ui.coupling_profile.findData('custom'))
        del blocker
        self._edited()

    def _mode_changed(self, *_args):
        if self._disposed or self._restoring:
            return
        self.refresh(apply=False)
        if self.ui.recommendation_mode.currentData() == 'auto':
            self._apply()

    def _edited(self, *_args):
        if self._disposed or self._restoring or self._applying:
            return
        self.ui.recommendation_mode.setCurrentIndex(self.ui.recommendation_mode.findData('manual'))
        self._show()

    def cleanup(self):
        if self._disposed:
            return
        self._disposed = True
        for control in self._controls:
            control.valueChanged.disconnect(self._edited)
        self.ui.recommendation_mode.currentIndexChanged.disconnect(self._mode_changed)
        self.ui.recommendation_mode.activated.disconnect(self._mode_changed)
        self.ui.coupling_profile.currentIndexChanged.disconnect(self._coupling_changed)
        self.ui.multiband_link.valueChanged.disconnect(self._link_edited)
        self.ui.unknown_band_edit.textChanged.disconnect(self.refresh)
        self.selection.remove_selection_changed_callback(self.refresh)
