"""Capture diagnostic kernels or reuse the immutable kernels of an inspected recipe."""
from collections.abc import Callable
from copy import deepcopy
from weakref import WeakKeyDictionary

from napari.layers import Image
import numpy as np

from threei.processing.frame_data import sampled_psf_t
from threei.processing.psf_payload import encode, decode
from threei.ui.layers import image_layer_adapter_t
from threei.ui.psf.frame_state import identity
from threei.source_file import file_stamp
from threei.image_exclusion import snapshot_t as image_masks_t, from_payload as masks_from_payload


def _signature(layer):
    return identity(layer), file_stamp(str(layer.metadata.get('fits_path', ''))), image_layer_adapter_t(layer).target_center_yx()


def validate(inputs, payloads):
    if not isinstance(payloads, list) or len(inputs) != len(payloads):
        raise ValueError('PSF recipe must contain one kernel per input')
    for payload in payloads:
        if not isinstance(payload, dict) or set(payload) not in ({'hdu', 'center_yx', 'psf', 'source_stamp'}, {'hdu', 'center_yx', 'psf', 'source_stamp', 'image_masks'}):
            raise ValueError('Invalid PSF source binding')
        if not isinstance(payload['hdu'], int) or payload['hdu'] < 0:
            raise ValueError('Invalid PSF HDU')
        stamp = payload['source_stamp']
        if not isinstance(stamp, (list, tuple)) or len(stamp) != 2 or any(type(v) is not int for v in stamp):
            raise ValueError('Invalid PSF source revision')
        center = payload['center_yx']
        if not isinstance(center, (list, tuple)) or len(center) != 2 or not np.isfinite(center).all():
            raise ValueError('Invalid PSF target center')
        decode(payload['psf'])
        if payload.get('image_masks') is not None:
            masks_from_payload(payload['image_masks'])


def validate_sources(layers, payloads):
    validate(layers, payloads)
    for layer, payload in zip(layers, payloads, strict=True):
        key, stamp, center = _signature(layer)
        if (payload['hdu'] != key.hdu or tuple(payload['center_yx']) != center
                or tuple(payload['source_stamp']) != stamp):
            raise ValueError(f'{layer.name}: saved MFSR PSF source changed; rerun before saving a resumable session')


def rebind(layers, payloads):
    """Only for checksum-verified archived sources after extraction."""
    validate(layers, payloads)
    values = deepcopy(payloads)
    for layer, payload in zip(layers, values, strict=True):
        key, stamp, center = _signature(layer)
        if stamp is None or payload['hdu'] != key.hdu or tuple(payload['center_yx']) != center:
            raise ValueError('Archived PSF source binding differs from its input')
        payload['source_stamp'] = list(stamp)
    return values


class psf_inputs_controller_t:
    def __init__(self):
        self._provider: Callable[[Image], sampled_psf_t] | None = None
        self._recipe = WeakKeyDictionary()
        self._mask_getter: Callable[[Image], image_masks_t | None] | None = None

    def bind(self, provider: Callable[[Image], sampled_psf_t], mask_getter: Callable[[Image], image_masks_t | None] | None = None):
        self._provider = provider
        self._mask_getter = mask_getter

    def restore_recipe(self, layers, payloads):
        self._recipe.clear()
        if payloads is None:
            return
        validate(layers, payloads)
        for layer, payload in zip(layers, payloads, strict=True):
            key, stamp, center = _signature(layer)
            if payload['hdu'] != key.hdu:
                raise ValueError('Saved PSF differs from source HDU or target center')
            self._recipe[layer] = ((key, stamp, center), deepcopy(payload))

    def capture(self, layers) -> list[dict]:
        result, errors = [], []
        for layer in layers:
            try:
                signature = _signature(layer)
                saved = self._recipe.get(layer)
                if saved is not None:
                    if (saved[0] != signature or signature[1] is None
                            or tuple(saved[1]['center_yx']) != signature[2]
                            or tuple(saved[1]['source_stamp']) != signature[1]):
                        raise ValueError('Saved recipe PSF is stale; select source layers and rerun diagnostics')
                    payload = deepcopy(saved[1])
                    if "image_masks" in payload:
                        current = self._mask_getter(layer) if self._mask_getter is not None else None
                        previous = masks_from_payload(payload["image_masks"]) if payload["image_masks"] is not None else None
                        if current != previous:
                            raise ValueError("Saved recipe PSF masks changed; rerun PSF diagnostics")
                else:
                    if self._provider is None:
                        raise ValueError('PSF diagnostics is not connected')
                    psf = self._provider(layer)
                    key, stamp, center = signature
                    if stamp is None or center is None:
                        raise ValueError('Source or target center is unavailable')
                    payload = {'hdu': key.hdu, 'center_yx': list(center), 'psf': encode(psf), 'source_stamp': list(stamp)}
                    if self._mask_getter is not None:
                        masks = self._mask_getter(layer)
                        payload['image_masks'] = None if masks is None else masks.to_payload()
                result.append(payload)
            except ValueError as error:
                errors.append(f'{layer.name}: {error}')
        if errors:
            raise ValueError('PSF reconstruction cannot start:\n' + '\n'.join(errors))
        return result

    def snapshot_recipe(self, layers):
        if not self._recipe or any(layer not in self._recipe for layer in layers):
            return None
        return [deepcopy(self._recipe[layer][1]) for layer in layers]

    def clear_recipe(self):
        self._recipe.clear()

    def cleanup(self):
        self._recipe.clear()
        self._provider = None
        self._mask_getter = None
