"""PSF archive ownership: capture, validation, rebinding and offline restoration."""
from copy import deepcopy
from dataclasses import replace
from typing import cast

import numpy as np

from threei.processing.compute_manager import compute_manager_t
from threei.processing.psf_models import MAXIMUM_DISPLACEMENT
from threei.ui.common.layer_types import LAYER_TYPE_KEY, LAYER_TYPE_FITS_INPUT
from threei.ui.psf.controller import psf_panel_controller_t
from threei.ui.psf.frame_state import identity, state_t
from threei.source_file import file_stamp
from threei.ui.psf.session_codec import encode, decode
from threei.ui.psf.session_models import frame_t, snapshot_t

VERSION = 10


def snapshot(viewer, ids, arrays, checkpoint=None):
    panel = psf_panel_controller_t.get(viewer)
    if panel is None:
        return None
    if panel.has_unsettled_work:
        raise ValueError('Wait for PSF diagnostics and Gaia requests before saving')
    frames = []
    for layer in panel.source_selection.layers:
        if checkpoint is not None:
            checkpoint(f"Preparing PSF: {layer.name}")
        saved = panel._state(layer)
        stamp = file_stamp(saved.identity.path)
        catalogue = panel.catalogue.snapshot_for(layer)
        if catalogue is not None and catalogue.source_stamp != stamp:
            catalogue = None
        request, result, status = saved.request, saved.result, saved.status
        if result is not None:
            try:
                valid = saved.stamp == stamp and request == panel._request_for(layer)
            except ValueError:
                valid = False
            if not valid:
                request, result, status = None, None, 'Source or settings changed; run diagnostics again.'
        frames.append(frame_t(ids[id(layer)], saved.identity.path, saved.identity.hdu,
                              stamp, saved.settings, request, result, catalogue, status))
    current = panel.source_selection.current
    value = snapshot_t(tuple(frames),
                       tuple(ids[id(layer)] for layer in panel.source_selection.checked),
                       ids[id(current)] if current is not None else None,
                       panel.source_selection.manual_checks,
                       panel.ui.show_exclusion.isChecked(), panel.ui.show_stars.isChecked())
    return {'version': VERSION, 'state': encode(value, arrays)}


def read(payload, arrays) -> tuple[snapshot_t | None, set[str]]:
    if payload is None:
        return None, set()
    if not isinstance(payload, dict) or set(payload) != {'version', 'state'} or payload['version'] not in (1, 2, 3, 4, 5, 6, 7, 8, 9, VERSION):
        raise ValueError('Unsupported PSF session version')
    if payload['version'] < 5:
        payload = deepcopy(payload)
        for frame in payload['state']['frames']:
            frame['settings'].setdefault('diagnostic_model', 'gaussian')
            if frame.get('request') is not None:
                frame['request'].setdefault('diagnostic_model', 'gaussian')
            result = frame.get('result')
            if result is not None:
                result.setdefault('geometry', None)
                result.setdefault('stamp_radius', 15)
                result['estimation'].setdefault('diagnostic_model', 'gaussian')
                for star in result['estimation']['stars']:
                    star.setdefault('trail_diagnostics', None)
                    comparison = star['trail_diagnostics']
                    if comparison is not None:
                        comparison.setdefault('moffat', None)
                        comparison.setdefault('moffat_delta_bic', None)
                        for key in ('trail', 'gaussian', 'moffat'):
                            profile = comparison.get(key)
                            if profile is not None:
                                for name in ('beta', 'beta_error', 'aperture_fraction'):
                                    profile.setdefault(name, None)
    if payload['version'] < 6:
        payload = deepcopy(payload)
        for frame in payload['state']['frames']:
            frame['settings'].setdefault('window_policy', 'fixed65')
            if frame.get('request') is not None:
                frame['request'].setdefault('window_policy', 'fixed65')
            result = frame.get('result')
            if result is not None:
                for star in result['estimation']['stars']:
                    comparison = star['trail_diagnostics']
                    if comparison is not None:
                        comparison.setdefault('window_reason', 'Fixed 65 (saved result)')
                        comparison.setdefault('assessment', None)
    if payload['version'] < 7:
        payload = deepcopy(payload)
        for frame in payload['state']['frames']:
            defaults = {'enabled': False, 'motion': 'fixed', 'equinox_jyear': None}
            frame['settings'].setdefault('reconstruction', defaults.copy())
            if frame.get('request') is not None:
                frame['request'].setdefault('reconstruction', defaults.copy())
            result = frame.get('result')
            if result is not None:
                result.setdefault('reconstruction', None)
                for star in result['estimation']['stars']:
                    comparison = star.get('trail_diagnostics')
                    if comparison is not None:
                        for name in ('trail', 'gaussian', 'moffat'):
                            if comparison.get(name) is not None:
                                comparison[name].setdefault('parameters', None)
    if payload['version'] < 8:
        payload = deepcopy(payload)
        for frame in payload['state']['frames']:
            frame['settings']['reconstruction'].setdefault('export_common', False)
            if frame.get('request') is not None:
                frame['request']['reconstruction'].setdefault('export_common', False)
            result = frame.get('result')
            if result is not None and result.get('reconstruction') is not None:
                result['reconstruction'].setdefault('common', None)
    if payload["version"] < 9:
        payload = deepcopy(payload)
        for frame in payload["state"]["frames"]:
            frame["settings"].setdefault("use_image_masks", False)
            if frame.get("request") is not None:
                frame["request"].setdefault("image_masks", None)
            if frame.get("result") is not None:
                frame["result"].setdefault("masked_pixels", 0)
    if payload['version'] < 10:
        payload = deepcopy(payload)
        for frame in payload['state']['frames']:
            frame['settings']['reconstruction'].setdefault('extended_search', False)
            if frame.get('request') is not None:
                frame['request']['reconstruction'].setdefault('extended_search', False)
            result = frame.get('result')
            reconstruction = result.get('reconstruction') if result is not None else None
            if reconstruction is not None:
                for fold in reconstruction['folds']:
                    fold['fit'].setdefault('search', None)
                if reconstruction.get('common') is not None:
                    reconstruction['common']['fit'].setdefault('search', None)
    used: set[str] = set()
    value = cast(snapshot_t, decode(payload['state'], snapshot_t, arrays, used))
    keys = [frame.layer for frame in value.frames]
    if len(keys) != len(set(keys)) or len(value.checked) != len(set(value.checked)):
        raise ValueError('Duplicate PSF frame references')
    if not set(value.checked) <= set(keys) or (value.current is not None and value.current not in keys):
        raise ValueError('Invalid PSF frame selection')
    if payload['version'] == 1:
        if (value.current is not None and value.current not in value.checked) or bool(value.checked) != (value.current is not None):
            raise ValueError('Invalid legacy PSF current frame')
    elif bool(keys) != (value.current is not None):
        raise ValueError('Invalid PSF current frame')
    for frame in value.frames:
        _validate_frame(frame)
    return value, used


def _validate_frame(frame: frame_t):
    settings = frame.settings
    from threei.processing.reconstruction.models import validate_options
    validate_options(settings.reconstruction)
    parameters = settings.parameters
    if (frame.hdu < 0 or settings.candidates not in ('peaks', 'gaia')
            or settings.exclusion not in ('auto', 'manual') or not 16 <= settings.radius <= 100000
            or not np.all(np.isfinite((*parameters.stars_xy, *parameters.target_xy, parameters.saturation)))
            or max(abs(v) for v in (*parameters.stars_xy, *parameters.target_xy)) > MAXIMUM_DISPLACEMENT
            or abs(parameters.saturation) > 1e12):
        raise ValueError('Invalid saved PSF settings')
    request, result, catalogue = frame.request, frame.result, frame.catalogue
    if (request is None) != (result is None):
        raise ValueError('Incomplete saved PSF result')
    if catalogue is not None and (frame.stamp is None or catalogue.source_stamp != frame.stamp):
        raise ValueError('Invalid Gaia source binding')
    if request is not None:
        if settings.use_image_masks != (request.image_masks is not None):
            raise ValueError("Saved PSF mask policy differs from request")
        if request.image_masks is not None:
            request.image_masks.validate()
        if request.tracking is not None and max(
                np.hypot(*request.tracking.stars_xy), np.hypot(*request.tracking.target_xy)) > MAXIMUM_DISPLACEMENT:
            raise ValueError('Invalid saved PSF tracking vector')
        if (frame.stamp is None or request.path != frame.path or request.hdu_index != frame.hdu
                or request.candidate_mode != settings.candidates
                or request.diagnostic_model != settings.diagnostic_model
                or request.window_policy != settings.window_policy
                or request.reconstruction != settings.reconstruction
                or request.exclusion_mode != settings.exclusion or request.exclusion_radius != settings.radius
                or request.tracking != parameters.tracking()
                or request.saturation != (parameters.saturation if parameters.saturation_known else None)
                or not np.all(np.isfinite(request.center_yx))):
            raise ValueError('Saved PSF request differs from source/settings')
        if request.candidate_mode == 'gaia' and (
                catalogue is None or request.catalogue != catalogue.catalogue.catalogue
                or request.catalogue_stamp != frame.stamp):
            raise ValueError('Saved PSF catalogue differs from diagnostic input')
    if result is None:
        return
    if result.masked_pixels < 0:
        raise ValueError("Invalid PSF excluded pixel count")
    if request is not None and request.image_masks is not None:
        if ((result.exclusion is not None and request.image_masks.shape != result.exclusion.shape)
                or result.masked_pixels > np.prod(request.image_masks.shape)):
            raise ValueError("Saved PSF masks differ from source shape")
    if request is None or result.estimation.diagnostic_model != request.diagnostic_model:
        raise ValueError('Saved PSF result model differs from request')
    if result.estimation.diagnostic_model == 'moffat' and result.estimation.psf is not None:
        raise ValueError('Moffat diagnostic cannot supply a target kernel')
    from threei.ui.psf.reconstruction_validation import validate_result
    validate_result(result.reconstruction, request.reconstruction)
    common = None if result.reconstruction is None else result.reconstruction.common
    if common is not None and common.support.target_xy is not None and common.support.target_xy != request.center_yx[::-1]:
        raise ValueError('Common PSF support differs from saved target centre')
    if result.stamp_radius < 8:
        raise ValueError('Invalid PSF stamp radius')
    if result.geometry is not None:
        from threei.source_geometry import from_payload
        from dataclasses import asdict
        from_payload(dict(version=1, **asdict(result.geometry)))
        if result.exclusion is not None and result.geometry.shape_yx != result.exclusion.shape:
            raise ValueError('PSF sections differ from source shape')
    if result.overview is not None and result.overview.pixels.shape != result.overview.excluded.shape:
        raise ValueError('Invalid PSF overview')
    if result.exclusion is not None and (
            result.exclusion.mask.normalized() is None or min(result.exclusion.shape) <= 0):
        raise ValueError('Invalid PSF exclusion')
    for star in result.estimation.stars:
        if not np.all(np.isfinite(star.candidate_xy)):
            raise ValueError('Invalid PSF candidate')
        if star.covariance is not None and star.covariance.shape != (2, 2):
            raise ValueError('Invalid PSF covariance')
        if star.preview is not None:
            for image in (star.preview.model, star.preview.residual):
                if image is not None and image.shape != star.preview.science.shape:
                    raise ValueError('Invalid PSF profile preview')
        comparison = star.trail_diagnostics
        if comparison is not None:
            if comparison.radius not in ((20, 24, 28, 32) if request.window_policy == 'auto' and request.diagnostic_model == 'moffat' else (32,)) or any(value is not None and not np.isfinite(value)
                                              for value in (comparison.delta_bic, comparison.moffat_delta_bic)):
                raise ValueError('Invalid stellar comparison')
            if (comparison.trail is None) != (comparison.gaussian is None):
                raise ValueError('Incomplete stellar comparison')
            for profile in (comparison.trail, comparison.gaussian, comparison.moffat):
                if profile is None:
                    continue
                if profile.parameters is not None and (len(profile.parameters) != (10 if profile is comparison.moffat else 9)
                                                      or not np.all(np.isfinite(profile.parameters))):
                    raise ValueError('Invalid saved profile parameters')
                if profile is comparison.moffat:
                    if (profile.beta is None or not np.isfinite(profile.beta) or not 1.2 <= profile.beta <= 20
                            or profile.aperture_fraction is None or not np.isfinite(profile.aperture_fraction)
                            or not 0 <= profile.aperture_fraction <= 1.001
                            or (profile.beta_error is not None and (not np.isfinite(profile.beta_error) or profile.beta_error < 0))):
                        raise ValueError('Invalid Moffat parameters')
                elif any(value is not None for value in (profile.beta, profile.beta_error, profile.aperture_fraction)):
                    raise ValueError('Unexpected Moffat parameters in Gaussian fit')
                if (not np.all(np.isfinite((profile.reduced_chi2, profile.core_sigma_px,
                                           profile.extent_px, profile.angle_deg)))
                        or profile.reduced_chi2 < 0 or profile.core_sigma_px <= 0 or profile.extent_px <= 0
                        or not 0 <= profile.angle_deg < 180
                        or (profile.flux_snr is not None and (not np.isfinite(profile.flux_snr) or profile.flux_snr < 0))):
                    raise ValueError('Invalid stellar fit values')
                preview = profile.preview
                for image in (preview.science, preview.model, preview.residual):
                    if image is None or image.shape != (2*comparison.radius+1, 2*comparison.radius+1) or not np.all(np.isfinite(image)):
                        raise ValueError('Invalid stellar comparison preview')
            if comparison.assessment is not None:
                from threei.ui.psf.assessment_validation import validate as validate_assessment
                if comparison.moffat is None or request.diagnostic_model != 'moffat':
                    raise ValueError('Assessment requires a Moffat fit')
                validate_assessment(comparison.assessment, comparison.radius)
    psf = result.estimation.psf
    if psf is not None and (not np.all(np.isfinite(psf.kernel)) or np.any(psf.kernel < 0)
                           or any(size % 2 != 1 for size in psf.kernel.shape)
                           or not np.isclose(psf.kernel.sum(), 1.)):
        raise ValueError('Invalid saved PSF kernel')


def validate(payload, arrays, records, source_paths, source_stamps) -> set[str]:
    value, used = read(payload, arrays)
    if value is None:
        return used
    layers = {record['id']: record['layer'] for record in records}
    if used & set(layers):
        raise ValueError('PSF arrays must not alias image layer arrays')
    for frame in value.frames:
        if frame.layer not in layers:
            raise ValueError('PSF references a missing source layer')
        layer = layers[frame.layer]
        metadata = layer['metadata']
        if frame.request is not None and frame.request.image_masks is not None and frame.request.image_masks.shape != tuple(arrays[frame.layer].shape):
            raise ValueError('PSF image masks differ from archived source array shape')
        if (metadata.get(LAYER_TYPE_KEY) != LAYER_TYPE_FITS_INPUT
                or metadata.get('fits_path') != frame.path or metadata.get('fits_hdu_index') != frame.hdu
                or frame.path not in source_paths):
            raise ValueError('Invalid saved PSF FITS/HDU binding')
        if frame.result is not None or frame.catalogue is not None:
            expected = source_stamps.get(source_paths[frame.path])
            if source_stamps and (expected is None or tuple(expected) != frame.stamp):
                raise ValueError('PSF source stamp differs from archived source')
        if frame.result is not None:
            request = frame.request
            center = metadata.get('target_center_yx')
            if request is None or center is None or tuple(center) != request.center_yx:
                raise ValueError('PSF target center differs from source')
            if frame.result.exclusion is not None and tuple(layer['shape']) != frame.result.exclusion.shape:
                raise ValueError('PSF exclusion differs from source shape')
        if frame.catalogue is not None and tuple(layer['shape']) != frame.catalogue.geometry.shape_yx:
            raise ValueError('Gaia geometry differs from source shape')
    return used


def clear(viewer):
    panel = psf_panel_controller_t.get(viewer)
    if panel is None:
        return
    if panel.has_unsettled_work:
        raise ValueError('Cannot replace PSF state during computation')
    panel._generation += 1
    panel._clear_display()
    panel._states.clear()
    panel.catalogue.reset()
    panel._current_layer = panel._current_identity = None
    panel.ui.batch_status.setText('')
    panel.source_selection.restore((), None, False)


def restore(viewer, payload, arrays, layers, checkpoint=None):
    value, _ = read(payload, arrays)
    panel = psf_panel_controller_t.get(viewer)
    if panel is None:
        if value is None:
            return
        panel = psf_panel_controller_t.setup(viewer)
    clear(viewer)
    panel._restoring = True
    try:
        panel.ui.show_exclusion.setChecked(value.show_exclusion if value else True)
        panel.ui.show_stars.setChecked(value.show_stars if value else True)
        if value is not None:
            for frame in value.frames:
                if checkpoint is not None:
                    checkpoint("Restoring PSF frame…")
                layer = layers[frame.layer]
                key = identity(layer)
                stamp = file_stamp(key.path)
                if stamp is None and (frame.result is not None or frame.catalogue is not None):
                    raise ValueError('Restored PSF source is missing')
                catalogue = frame.catalogue
                if catalogue is not None:
                    catalogue = replace(catalogue, source_stamp=stamp,
                                        catalogue=replace(catalogue.catalogue, cached=True))
                    panel.catalogue.accept(layer, catalogue)
                request = frame.request
                if request is not None:
                    request = replace(request, path=key.path, hdu_index=key.hdu,
                                      catalogue_stamp=stamp if request.candidate_mode == 'gaia' else None)
                saved = state_t(key, frame.settings, request, frame.result, stamp, frame.status)
                panel._states[layer] = saved
            panel.source_selection.restore(tuple(layers[key] for key in value.checked),
                                           layers.get(value.current), value.manual_checks)
            for layer, saved in panel._states.items():
                panel.source_selection.set_status(layer, saved.status, saved.result)
        else:
            panel.source_selection.restore((), None, False)
    finally:
        panel._restoring = False
    panel._current_layer = panel._current_identity = None
    panel._selection_changed()


def source_readers(viewer) -> tuple[compute_manager_t, ...]:
    """Retain reader lifetimes until session-owned FITS assets can be released."""
    panel = psf_panel_controller_t.get(viewer)
    return () if panel is None else (panel.batch.manager, panel.catalogue._manager)
