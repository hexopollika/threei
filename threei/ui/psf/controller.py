"""Viewer-owned frame settings, batch diagnostics and current-frame presentation."""
from pathlib import Path
from weakref import WeakKeyDictionary
from dataclasses import replace
from collections.abc import Callable
import numpy as np
from typing import cast
from threei.ui.psf.qt_cleanup import disconnect

from threei.processing.psf_models import diagnostic_model_t, window_policy_t
from threei.ui.psf.profile_display import stars as display_stars, notes as profile_notes

from qtpy.QtCore import QSignalBlocker, Qt
from qtpy.compat import isalive
from napari.layers import Image

from threei.ui.psf.readiness import readiness_t, STALE_REASON
from threei.processing.frame_data import sampled_psf_t
from threei.processing.psf_payload import encode, decode

from threei.ui.layers import image_layer_adapter_t
from threei.ui.common.viewer_component_base import viewer_component_t
from threei.ui.common.dock import add_tabbed_dock_widget, scrollable_dock_content
from threei.ui.psf.batch import batch_controller_t, item_t, outcome_t
from threei.ui.psf.catalogue_controller import catalogue_controller_t
from threei.ui.psf.frame_state import state_t, settings_t, source_snapshot_t, identity
from threei.source_file import file_stamp
from threei.ui.psf.panel_widgets import psf_diagnostics_panel_widgets_t
from threei.ui.psf.source_selection import source_selection_t
from threei.ui.psf.task import request_t, result_t
from threei.ui.psf.sections_widgets import sections_panel_widgets_t
from threei.ui.psf.dialog import psf_diagnostics_dialog_t
from threei.ui.psf.exclusion_visual import exclusion_visual_t
from threei.ui.psf.stars_visual import stars_visual_t
from threei.ui.masks.registry import image_mask_registry_t, image_mask_change_event_t
from threei.ui.masks.scientific import capture as capture_masks


class psf_panel_controller_t(viewer_component_t):
    @classmethod
    def setup (cls, viewer, *, roi_provider: Callable[[Image], tuple[float, float, float, float] | None] | None = None, mask_registry: image_mask_registry_t | None = None):
        existing = cls.get (viewer)
        if existing is not None:
            if roi_provider is not None and existing._roi_provider != roi_provider:
                raise ValueError ('PSF already initialized with a different ROI provider')
            if mask_registry is not None and existing._mask_registry is not mask_registry:
                raise ValueError("PSF already initialized with a different mask registry")
            return existing
        instance = cls (viewer, roi_provider = roi_provider, mask_registry=mask_registry)
        cls._instances [viewer] = instance
        return instance

    def __init__ (self, viewer, *, roi_provider: Callable[[Image], tuple[float, float, float, float] | None] | None = None, mask_registry: image_mask_registry_t | None = None):
        self.viewer = viewer
        self._disposed = False
        self._generation = 0
        self._dialog = None
        self._roi_provider = roi_provider
        self._mask_registry = mask_registry if mask_registry is not None else image_mask_registry_t.get(viewer)
        self._restoring = False
        self._current_layer = None
        self._current_identity = None
        self._states = WeakKeyDictionary()
        self._batch_sources: dict[int, source_snapshot_t] = {}
        self._batch_generation = 0
        self._batch_counts = [0, 0, 0]
        self._batch_total = 0
        self._exclusion_visual = exclusion_visual_t(viewer)
        self._stars_visual = stars_visual_t(viewer)
        self.ui = psf_diagnostics_panel_widgets_t()
        self.catalogue = catalogue_controller_t(viewer, self.ui.catalogue, self._catalogue_changed)
        self.batch = batch_controller_t(viewer, self.catalogue.client, self._batch_received, self._batch_finished)
        self.source_selection = source_selection_t(viewer, self.ui.sources,
                                                   self._selection_changed, self._input_changed, self._target_status, self._state)
        self.dock = add_tabbed_dock_widget(
            viewer, scrollable_dock_content(self.ui.panel, minimum_width_px=300),
            area='right', name='PSF', group='analysis', selected=False, accent='#af97d4')
        self.ui.panel.destroyed.connect(self._on_window_destroyed)
        self.ui.sources.destroyed.connect(self._on_window_destroyed)
        self.viewer.window._qt_window.destroyed.connect(self._on_window_destroyed)
        self.ui.show_exclusion.toggled.connect(self._exclusion_visual.set_visible)
        self.ui.show_stars.toggled.connect(self._stars_visual.set_visible)
        self.ui.parameters.changed.connect(self._settings_changed)
        self.ui.button.clicked.connect(self.start)
        self.ui.view_result.clicked.connect(self.view_result)
        self.ui.radius.valueChanged.connect(self._settings_changed)
        self.ui.mode.currentIndexChanged.connect(self._settings_changed)
        self.ui.candidates.currentIndexChanged.connect(self._settings_changed)
        self.ui.model.currentIndexChanged.connect(self._settings_changed)
        self.ui.window.currentIndexChanged.connect(self._settings_changed)
        self.ui.reconstruction.changed.connect(self._settings_changed)
        self.ui.use_image_masks.toggled.connect(self._settings_changed)
        if self._mask_registry is not None:
            self._mask_registry.register_handler(self)
        self.source_selection.refresh()

    @property
    def has_unsettled_work(self) -> bool:
        return (self.batch.has_unsettled_work or self.catalogue.has_unsettled_work)

    def readiness(self, layer: Image) -> readiness_t:
        """Inspect availability without fitting, querying Gaia or changing selection."""
        if self._disposed or layer not in self.source_selection.layers:
            return readiness_t('Missing', 'PSF source is unavailable.')
        saved = self._states.get(layer)
        if saved is None:
            return readiness_t('Missing', 'Run PSF diagnostics for this frame.')
        if saved.identity != identity(layer):
            return readiness_t('Stale', STALE_REASON)
        if saved.result is None:
            stale = saved.status in (
                STALE_REASON, 'Source changed; run diagnostics again.',
                'Settings changed; run diagnostics again.',
                'Catalogue changed; run diagnostics again.')
            return readiness_t('Stale' if stale else 'Missing',
                               saved.status or 'Run PSF diagnostics for this frame.')
        stamp = file_stamp(saved.identity.path)
        try:
            valid = stamp is not None and saved.stamp == stamp and saved.request == self._request_for(layer)
        except ValueError:
            valid = False
        if not valid:
            return readiness_t('Stale', STALE_REASON)
        if saved.settings.diagnostic_model == 'moffat' and saved.settings.reconstruction.export_common:
            try:
                psf = self._common_snapshot(saved)
            except ValueError as exc:
                return readiness_t('Missing', str(exc))
            return readiness_t('Available', psf.assessment)
        if saved.settings.diagnostic_model == 'moffat':
            if not saved.settings.reconstruction.enabled:
                return readiness_t('Missing', f'{Path(saved.identity.path).name}: Reconstruction is disabled for this frame. '
                    'Select this frame in PSF, enable reconstruction and run diagnostics.')
            return readiness_t('Missing', f'{Path(saved.identity.path).name}: Full common PSF is not assigned to MFSR for this frame. '
                'Select this frame in PSF and check Use full common PSF for MFSR.')
        estimation = saved.result.estimation
        if estimation.psf is None:
            return readiness_t('Missing', '\n'.join(estimation.limitations) or 'Diagnostics did not produce a target PSF.')
        psf = estimation.psf
        return readiness_t('Available', '\n'.join(
            ('Experimental target PSF.', psf.origin.description, psf.assessment, *estimation.limitations)))

    def _target_status(self, layer: Image) -> tuple[str, str]:
        value = self.readiness(layer)
        if value.status == 'Available':
            label = 'Available (experimental)'
        elif value.status == 'Stale':
            label = 'Recalculate'
        else:
            saved = self._states.get(layer)
            if saved is not None and saved.settings.diagnostic_model == 'moffat':
                options = saved.settings.reconstruction
                label = ('Reconstruction off' if not options.enabled else
                         'Not assigned' if not options.export_common else 'Unavailable')
            else:
                label = 'Unavailable'
        return label, value.reason

    def kernel_snapshot(self, layer: Image) -> sampled_psf_t:
        value = self.readiness(layer)
        if value.status != 'Available':
            raise ValueError(value.reason)
        result = self._states[layer].result
        assert result is not None
        saved = self._states[layer]
        if saved.settings.diagnostic_model == 'moffat' and saved.settings.reconstruction.export_common:
            return decode(encode(self._common_snapshot(saved)))
        assert result.estimation.psf is not None
        return decode(encode(result.estimation.psf))

    @staticmethod
    def _common_snapshot(saved: state_t) -> sampled_psf_t:
        from threei.processing.reconstruction.target import snapshot
        if saved.result is None or saved.result.reconstruction is None:
            raise ValueError('Run Moffat reconstruction to obtain the full common PSF')
        tracking = saved.settings.parameters.tracking()
        if tracking is not None and np.hypot(*tracking.target_xy) > 1e-12:
            raise ValueError('Stationary PSF export requires zero target displacement')
        return snapshot(saved.result.reconstruction)

    def _reference(self):
        layer = self.source_selection.current
        if layer is None or layer not in self.viewer.layers:
            raise ValueError('Select a source FITS frame.')
        return layer

    def _state(self, layer) -> state_t:
        key = identity(layer)
        saved = self._states.get(layer)
        if saved is None or saved.identity != key:
            saved = state_t(key)
            self._states[layer] = saved
        return saved

    def _capture_settings(self) -> settings_t:
        return settings_t(self.ui.parameters.state(), str(self.ui.candidates.currentData()),
                          str(self.ui.mode.currentData()), int(self.ui.radius.value()),
                          cast(diagnostic_model_t, self.ui.model.currentData()),
                          cast(window_policy_t, self.ui.window.currentData()), self.ui.reconstruction.state(), self.ui.use_image_masks.isChecked())

    def _restore_settings(self, settings: settings_t):
        self._restoring = True
        try:
            blockers = [QSignalBlocker(widget) for widget in
                        (self.ui.model, self.ui.window, self.ui.candidates, self.ui.mode, self.ui.radius, self.ui.use_image_masks)]
            self.ui.parameters.restore(settings.parameters)
            self.ui.reconstruction.restore(settings.reconstruction)
            self.ui.model.setCurrentIndex(self.ui.model.findData(settings.diagnostic_model))
            self.ui.window.setCurrentIndex(self.ui.window.findData(settings.window_policy))
            self.ui.candidates.setCurrentIndex(self.ui.candidates.findData(settings.candidates))
            self.ui.mode.setCurrentIndex(self.ui.mode.findData(settings.exclusion))
            self.ui.radius.setValue(settings.radius)
            self.ui.use_image_masks.setChecked(settings.use_image_masks)
            del blockers
        finally:
            self._restoring = False

    def _settings_changed(self, *_args):
        if self._disposed or self._restoring or self._current_layer is None:
            return
        saved = self._state(self._current_layer)
        settings = self._capture_settings()
        assignment_only = (settings != saved.settings and
                           replace(settings, reconstruction=replace(settings.reconstruction,
                               export_common=saved.settings.reconstruction.export_common)) == saved.settings)
        saved.settings = settings
        if assignment_only and not self.batch.running:
            if saved.request is not None:
                saved.request = replace(saved.request, reconstruction=replace(saved.request.reconstruction,
                    export_common=settings.reconstruction.export_common))
            self._display_current()
            self._update_controls()
        else:
            self.invalidate()

    def _selection_changed(self):
        if self._disposed or self._restoring:
            return
        for layer in tuple(self._states):
            if layer not in self.source_selection.layers:
                del self._states[layer]
        layer = self.source_selection.current
        key = None if layer is None else identity(layer)
        changed = layer is not self._current_layer or key != self._current_identity
        self._current_layer, self._current_identity = layer, key
        self.catalogue.sync_source(layer)
        if changed:
            reopen = self._dialog is not None and self._dialog.isVisible()
            self._restore_settings(settings_t() if layer is None else self._state(layer).settings)
            self._display_current(reopen)
        self._update_controls()

    def _input_changed(self, layer):
        if self._disposed:
            return
        saved = self._states.get(layer)
        if saved is not None:
            if saved.identity != identity(layer):
                self._states[layer] = state_t(identity(layer), status=STALE_REASON)
            else:
                saved.result = None
                saved.request = None
                saved.status = 'Source changed; run diagnostics again.'
            self.source_selection.set_status(layer, 'Source changed')
        if layer is self._current_layer:
            self._clear_display()
            self.ui.status.setText('Source changed; run diagnostics again.')
            self.ui.sources.detail.setText(self.ui.status.text())

    def _request_for(self, layer) -> request_t:
        if layer not in self.source_selection.layers:
            raise ValueError('Source FITS frame was removed or changed type.')
        center = image_layer_adapter_t(layer).target_center_yx()
        if center is None:
            raise ValueError('Set the target center with Core Search.')
        settings = self._state(layer).settings
        key = identity(layer)
        if not key.path or key.hdu < 0:
            raise ValueError('Source FITS is unavailable.')
        catalogue = self.catalogue.snapshot_for(layer) if settings.candidates == 'gaia' else None
        parameters = settings.parameters
        return request_t(key.path, key.hdu, (float(center[0]), float(center[1])),
                         float(settings.radius), settings.exclusion, parameters.tracking(),
                         parameters.saturation if parameters.saturation_known else None,
                         settings.candidates, None if catalogue is None else catalogue.catalogue.catalogue,
                         None if catalogue is None else catalogue.source_stamp, settings.diagnostic_model, settings.window_policy,
                         settings.reconstruction, self.image_masks_snapshot(layer))

    def image_masks_snapshot(self, layer):
        if not self._state(layer).settings.use_image_masks:
            return None
        getter = self._mask_registry.snapshot if self._mask_registry is not None else None
        return capture_masks(layer, getter)

    def on_image_masks_changed(self, event: image_mask_change_event_t):
        if self._disposed or self._restoring or not event.affects_processing:
            return
        layer = event.source_layer
        if not isinstance(layer, Image):
            return
        saved = self._states.get(layer) if layer is not None else None
        if saved is None or not saved.settings.use_image_masks:
            return
        saved.result, saved.request, saved.status = None, None, STALE_REASON
        self.source_selection.set_status(layer, STALE_REASON)
        if layer is self._current_layer:
            self._clear_display()
            self.ui.status.setText("Image masks changed; run PSF diagnostics again.")
        self._update_controls()

    def _current(self):
        layer = self._reference()
        return layer, self._request_for(layer)

    def start(self, *_args):
        if self._disposed or self.batch.running:
            return
        layers = self.source_selection.checked
        if not layers:
            self.ui.status.setText('Check at least one FITS frame.')
            return
        from threei.ui.super_resolution.task_runner import import_napari_fits_hdu
        validator = getattr(import_napari_fits_hdu(), 'validate_layer_preparation', None)
        try:
            if callable(validator):
                for layer in layers:
                    validator(layer)
        except ValueError as exc:
            self.ui.status.setText(str(exc))
            return
        self._generation += 1
        self._batch_generation = self._generation
        self._batch_counts = [0, 0, 0]
        self._batch_total = len(layers)
        self._batch_sources.clear()
        items = []
        self._clear_display()
        for token, layer in enumerate(layers):
            saved = self._state(layer)
            saved.result, saved.request, saved.status = None, None, 'Queued'
            self.source_selection.set_status(layer, 'Queued')
            self._batch_sources[token] = source_snapshot_t(layer, layer.data, saved.identity, file_stamp(saved.identity.path))
            try:
                items.append(item_t(token, str(layer.name), self._request_for(layer),
                                    workers=self.ui.workers.currentData()))
            except ValueError as error:
                items.append(item_t(token, str(layer.name), None, str(error)))
        self.ui.batch_status.setText(f'Processing {len(items)} checked frames…')
        current = self.source_selection.current
        if current in layers and self._state(current).settings.candidates == 'gaia':
            self.ui.catalogue.status.setText('Queued: Gaia catalogue and PSF diagnostics…')
        self.batch.start(tuple(items))
        self._update_controls()

    def _batch_received(self, item: item_t, outcome: outcome_t):
        if self._disposed:
            return
        source = self._batch_sources[item.token]
        layer = source.layer
        valid = (layer in self.viewer.layers and layer.data is source.data
                 and identity(layer) == source.identity
                 and file_stamp(source.identity.path) == source.stamp)
        if valid and item.request is not None:
            try:
                valid = self._request_for(layer) == item.request
            except ValueError:
                valid = False
        if valid and outcome.catalogue is not None:
            self.catalogue.accept(layer, outcome.catalogue)
        if (valid and item.request is not None and item.request.candidate_mode == 'gaia'
                and outcome.error and outcome.catalogue is None):
            if layer is self.source_selection.current:
                self.ui.catalogue.status.setText('Gaia diagnostics: ' + outcome.error)
        resolved_request = outcome.request or item.request
        error = outcome.error if valid else 'Source or settings changed; run diagnostics again.'
        if outcome.cancelled:
            self._batch_counts[2] += 1
        elif error:
            self._batch_counts[1] += 1
        else:
            self._batch_counts[0] += 1
        if layer in self.source_selection.layers:
            saved = self._state(layer)
            if not error and outcome.result is not None and resolved_request is not None:
                self._on_result(self._batch_generation, layer, source.data, resolved_request, outcome.result)
            else:
                saved.status = error
                self.source_selection.set_status(layer, error)
        completed = sum(self._batch_counts)
        self.ui.batch_status.setText(f'Processed {completed}/{self._batch_total} frames.')

    def _batch_finished(self, cancelled: bool):
        self._batch_sources.clear()
        if self._disposed:
            return
        good, failed, stopped = self._batch_counts
        prefix = 'Cancelled.' if cancelled else 'Finished.'
        self.ui.batch_status.setText(f'{prefix} Completed: {good}; failed: {failed}; not completed: {stopped}.')
        self._update_controls()
        self._display_current(True)

    def _on_result(self, generation, layer, data, request, result: result_t):
        if self._disposed or generation != self._generation:
            return
        if layer not in self.viewer.layers or layer.data is not data:
            if layer is self._current_layer:
                self.ui.status.setText('Source changed; run diagnostics again.')
            return
        try:
            current_request = self._request_for(layer)
        except ValueError:
            return
        if current_request != request:
            self._state(layer).status = 'Settings changed; run diagnostics again.'
            self.source_selection.set_status(layer, 'Settings changed')
            return
        saved = self._state(layer)
        saved.request, saved.result, saved.stamp = request, result, file_stamp(request.path)
        accepted = sum(star.accepted for star in display_stars(result.estimation))
        saved.status = f'{accepted}/{len(result.estimation.stars)} profiles accepted'
        self.source_selection.set_status(layer, saved.status, result)
        if layer is self._current_layer and not self.batch.running:
            self._display_current(True)

    def _clear_display(self):
        for group in (self.ui.sources.psf_group, self.ui.sources.kernel_variation_group,
                      self.ui.sources.evidence_group):
            if isalive(group):
                group.hide()
        for label in (self.ui.sources.kernel_variation, self.ui.sources.evidence):
            if isalive(label):
                label.clear()
        if self._dialog is not None:
            if isalive(self._dialog):
                self._dialog.close()
                self._dialog.deleteLater()
            else:
                self._dialog.cleanup()
            self._dialog = None
        self._exclusion_visual.clear()
        self._stars_visual.clear()
        if isalive(self.ui.view_result):
            self.ui.view_result.setEnabled(False)

    def _display_current(self, open_dialog: bool = False):
        self._clear_display()
        layer = self.source_selection.current
        if layer is None:
            self.ui.current_frame.setText('No frame selected')
            self.ui.current_frame.setToolTip('')
        else:
            key = identity(layer)
            self.ui.current_frame.setText(f'{Path(key.path).name} · HDU {key.hdu}')
            self.ui.current_frame.setToolTip(key.path+'\nLayer: '+str(layer.name))
        if layer is None:
            self.ui.status.setText('Select a FITS frame to inspect its settings and results.')
            self.ui.sources.detail.setText(self.ui.status.text())
            return
        saved = self._state(layer)
        if saved.result is not None:
            try:
                valid = saved.request == self._request_for(layer) and saved.stamp == file_stamp(saved.identity.path)
            except ValueError:
                valid = False
            if not valid:
                saved.result, saved.request = None, None
                saved.status = 'Source or settings changed; run diagnostics again.'
                self.source_selection.set_status(layer, saved.status)
        if saved.result is None or saved.request is None:
            self.ui.status.setText(saved.status or 'Set target center with Core Search; settings apply to this frame.')
            self.ui.sources.detail.setText(str(layer.name) + '\n' + self.ui.status.text())
            return
        self._render_result(layer, saved.request, saved.result, open_dialog)

    def view_result(self, *_args):
        if not self._disposed:
            self._display_current(True)

    def _update_controls(self):
        busy = self.batch.running
        current = self.source_selection.current is not None
        self.source_selection.refresh_target_statuses()
        self.ui.button.setText(f'Calculate checked frames — {len(self.source_selection.checked)}')
        self.ui.use_image_masks.setEnabled(current and not busy)
        self.ui.sources.setEnabled(not busy)
        self.ui.workers.setEnabled(not busy)
        self.ui.button.setEnabled(bool(self.source_selection.checked) and not busy)
        for control in (self.ui.model, self.ui.candidates, self.ui.mode, self.ui.parameters):
            control.setEnabled(current and not busy)
        self.ui.window.setEnabled(current and not busy and self.ui.model.currentData() == 'moffat')
        self.ui.reconstruction.setEnabled(current and not busy and self.ui.model.currentData() == 'moffat')
        self.ui.radius.setEnabled(current and not busy and self.ui.mode.currentData() == 'manual')
        if busy:
            self.ui.catalogue.refresh.setEnabled(False)
            self.ui.view_result.setEnabled(False)
        else:
            self.catalogue.sync_source(self.source_selection.current)

    def _catalogue_changed(self):
        if self._disposed:
            return
        if not self.batch.running:
            self.invalidate()
            return
        # An acquisition already in flight may finish while other frames run.
        # Request comparison rejects changed catalogue inputs for that frame.
        layer = self.source_selection.current
        if layer is not None and self._state(layer).settings.candidates == 'gaia':
            saved = self._state(layer)
            saved.result, saved.request = None, None
            saved.status = 'Catalogue changed; run diagnostics again.'
            self.source_selection.set_status(layer, saved.status)
            self._clear_display()
        self._update_controls()

    def invalidate(self, *_args):
        if self._disposed or self._restoring:
            return
        self.batch.cancel()
        self._generation += 1
        layer = self.source_selection.current
        if layer is not None:
            saved = self._state(layer)
            had_result = saved.result is not None or saved.status == STALE_REASON
            saved.result, saved.request = None, None
            saved.status = STALE_REASON if had_result else ''
            self.source_selection.set_status(layer, saved.status)
        self._clear_display()
        if self.catalogue.result is not None:
            self.ui.catalogue.geometry.setText('Geometry: header coordinates; run diagnostics to verify matching.')
        self.ui.status.setText('Current frame settings changed; run diagnostics again.')
        self.ui.sources.detail.setText(self.ui.status.text())
        self._update_controls()

    def cleanup(self):
        if self._disposed:
            return
        self._disposed = True
        self._roi_provider = None
        disconnect(self.ui.use_image_masks, 'toggled', self._settings_changed)
        if self._mask_registry is not None:
            self._mask_registry.unregister_handler(self)
        self._mask_registry = None
        self._generation += 1
        self.batch.cleanup()
        self._clear_display()
        type(self).clear(self.viewer)
        self.source_selection.cleanup()
        self.catalogue.cleanup()
        disconnect(self.ui.button, 'clicked', self.start)
        disconnect(self.ui.view_result, 'clicked', self.view_result)
        disconnect(self.ui.radius, 'valueChanged', self._settings_changed)
        disconnect(self.ui.mode, 'currentIndexChanged', self._settings_changed)
        disconnect(self.ui.candidates, 'currentIndexChanged', self._settings_changed)
        disconnect(self.ui.model, 'currentIndexChanged', self._settings_changed)
        disconnect(self.ui.window, 'currentIndexChanged', self._settings_changed)
        disconnect(self.ui.reconstruction, 'changed', self._settings_changed)
        self.ui.reconstruction.cleanup()
        disconnect(self.ui.show_exclusion, 'toggled', self._exclusion_visual.set_visible)
        disconnect(self.ui.show_stars, 'toggled', self._stars_visual.set_visible)
        self._exclusion_visual.dispose()
        self._stars_visual.dispose()
        disconnect(self.ui.parameters, 'changed', self._settings_changed)
        self.ui.parameters.cleanup()
        self._states.clear()
        self._batch_sources.clear()
        self._current_layer = None

    def _on_window_destroyed(self, *_args):
        self.cleanup()

    def _render_result(self, layer, request, result: result_t, open_dialog: bool):
        displayed = display_stars(result.estimation)
        accepted = sum(star.accepted for star in displayed)
        readiness = self.readiness(layer)
        target_psf = None
        if readiness.status == 'Available':
            try:
                target_psf = self.kernel_snapshot(layer)
            except ValueError as exc:
                readiness = readiness_t('Stale' if str(exc) == STALE_REASON else 'Missing', str(exc))
        common_selected = request.diagnostic_model == 'moffat' and request.reconstruction.export_common
        psf_status = 'Experimental target PSF available.' if readiness.status == 'Available' else 'Target PSF unavailable.'
        summary = f'{accepted} profiles accepted / {len(result.estimation.stars)} candidates. ' + psf_status
        if result.exclusion is not None:
            if not self._exclusion_visual.show(layer, result.exclusion, self.ui.show_exclusion.isChecked()):
                summary += ' Source overlay unavailable: image geometry differs or visual is missing.'
        if result.exclusion is not None:
            if not self._stars_visual.show(layer, displayed, result.exclusion.shape,
                                           self.ui.show_stars.isChecked(), result.geometry):
                summary += ' Star markers unavailable: source image geometry differs or visual is missing.'
        if result.matching is not None:
            self.ui.catalogue.geometry.setText(result.matching.summary())
        self.ui.status.setText(f'Diagnostics done for {layer.name}. See Target PSF above.')
        self.ui.sources.detail.setText(
            f'{layer.name}\nModel: {result.estimation.diagnostic_model}. '
            f'Diagnostics done: {accepted}/{len(result.estimation.stars)} profiles accepted.')
        labels = {
            'Tracking unknown: fits describe stellar profiles only; target PSF unavailable.':
                'Tracking unknown — stellar profiles only.',
            'Saturation threshold unknown: target PSF unavailable.':
                'Saturation threshold unknown.',
            'Too few independent accepted stars: target PSF unavailable.':
                'Too few independent accepted stars.',
            'Inconsistent star profiles: spatially constant target PSF unavailable.':
                'Star profiles are inconsistent across the frame.',
            'Experimental Gaussian model; no empirical wings or spatial PSF map.':
                'Model: experimental Gaussian; no empirical wings or spatial PSF map.',
        }
        limitations = profile_notes(result.estimation)
        model_notes = tuple(text for text in limitations if text.startswith('Experimental Gaussian model;'))
        reasons = tuple(text for text in limitations if text not in model_notes)
        available = readiness.status == 'Available'
        lines = [labels.get(text, text) for text in reasons]
        if request.diagnostic_model == 'moffat':
            lines = [readiness.reason]
        if not available and not lines:
            lines.append('Diagnostics did not produce a target PSF.')
        if target_psf is not None and not common_selected:
            lines.insert(0, target_psf.assessment)
        lines.extend(labels.get(text, text) for text in model_notes)
        if result.reconstruction is not None and not common_selected:
            from threei.ui.psf.reconstruction_display import summary as reconstruction_summary
            lines.insert(0, reconstruction_summary(result.reconstruction))
        self.ui.sources.psf_group.setTitle('Target PSF: ' + ('available (experimental)' if available else 'unavailable'))
        self.ui.sources.psf_reason.setText('\n'.join(lines))
        self.ui.sources.psf_group.show()
        if result.reconstruction is not None:
            from threei.ui.psf.reconstruction_display import evidence, variation
            self.ui.sources.evidence.setText(evidence(result.reconstruction, result.estimation.stars))
            self.ui.sources.evidence_group.show()
            self.ui.sources.kernel_variation.setText(variation(result.reconstruction))
            self.ui.sources.kernel_variation_group.show()
        else:
            self.ui.sources.evidence.clear()
            self.ui.sources.evidence_group.hide()
            self.ui.sources.kernel_variation.clear()
            self.ui.sources.kernel_variation_group.hide()
        self.ui.view_result.setEnabled(True)
        if not open_dialog:
            return
        tracking = 'Not supplied' if request.tracking is None else (
            f'Stars ΔX/ΔY={request.tracking.stars_xy}, target ΔX/ΔY={request.tracking.target_xy} px over full exposure')
        motion = ''
        if result.reconstruction is not None and result.reconstruction.motion is not None:
            value = result.reconstruction.motion
            motion = f'\nStellar motion for reconstruction: {value.status}. {value.description}'
        selection = 'Full common stationary reconstruction' if common_selected else 'Profile-based estimator'
        target_status = 'Target PSF for MFSR unavailable: '+readiness.reason
        saturation = 'Unknown' if request.saturation is None else f'Manual {request.saturation:g} in source SCI signal units'
        description = (summary + '\nSource: ' + request.path + f' [HDU {request.hdu_index}]'
                       + '\nTarget exclusion: ' + request.exclusion_mode + '. '
                       + 'Source ERR/DQ used when available.'
                       + (f' Image masks: {result.masked_pixels} pixels excluded.' if request.image_masks is not None else ' Image masks: disabled.')
                       + '\nManual tracking: ' + tracking + motion + '\nSaturation: ' + saturation
                       + '\nTarget PSF selection: ' + selection
                       + '\n' + '\n'.join(result.detection.notes + limitations))
        roi = self._roi_provider(layer) if self._roi_provider is not None else None
        sections = sections_panel_widgets_t(result, request.center_yx, roi)
        dialog = psf_diagnostics_dialog_t(self.ui.panel,
                                          'PSF diagnostics — ' + str(layer.name),
                                          description, result.estimation.stars, result.overview, target_psf,
                                          result.matching, sections, result.estimation.diagnostic_model, result.reconstruction,
                                          target_status=target_status)
        self._dialog = dialog
        dialog.selection_changed.connect(self._stars_visual.select)
        self._stars_visual.select(dialog.table.currentRow())
        dialog.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        dialog.show()
