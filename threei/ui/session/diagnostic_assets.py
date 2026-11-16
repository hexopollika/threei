"""Content-addressed transport for immutable MFSR forward evidence."""
from __future__ import annotations

from hashlib import sha256
from typing import Any

import numpy as np

from threei.operation import operation_control_t
from threei.processing.sr_psf_diagnostics import decode, encode

FIELDS = ('science', 'weight', 'prediction', 'residual')
METADATA_KEY = 'sr_psf_diagnostics'


def pack(state: dict, control: operation_control_t) -> tuple[dict, dict[str, np.ndarray]]:
    assets: dict[str, np.ndarray] = {}

    def diagnostics(values):
        result = []
        for value in values:
            control.check()
            payload = dict(encode(decode(value), binary=True))
            for field in FIELDS:
                array = np.ascontiguousarray(payload[field])
                digest = sha256()
                digest.update(array.dtype.str.encode())
                digest.update(str(array.shape).encode())
                digest.update(memoryview(array).cast('B'))
                key = digest.hexdigest()
                if key not in assets:
                    frozen = array.copy()
                    frozen.setflags(write=False)
                    assets[key] = frozen
                payload[field] = {'array': key}
            result.append(payload)
        return result

    return _walk(state, diagnostics), assets


def unpack(state: dict, assets: dict[str, np.ndarray], control: operation_control_t,
           *, binary: bool) -> dict:
    used: set[str] = set()

    def diagnostics(values):
        result = []
        for value in values:
            control.check()
            payload = dict(value)
            if binary:
                for field in FIELDS:
                    reference = payload.get(field)
                    if not isinstance(reference, dict) or set(reference) != {'array'}:
                        raise ValueError('Invalid MFSR diagnostic array reference')
                    key = reference['array']
                    if not isinstance(key, str) or key not in assets:
                        raise ValueError('Missing MFSR diagnostic array')
                    array = assets[key]
                    if array.dtype != np.dtype(float) or array.ndim != 2:
                        raise ValueError('Invalid MFSR diagnostic array dtype/shape')
                    array.setflags(write=False)
                    used.add(key)
                    payload[field] = array
            result.append(encode(decode(payload), binary=True))
        return result

    restored = _walk(state, diagnostics)
    if used != set(assets):
        raise ValueError('Unreferenced MFSR diagnostic arrays')
    return restored


def _walk(value: Any, diagnostics) -> Any:
    if isinstance(value, dict):
        return {key: diagnostics(item) if key == METADATA_KEY else _walk(item, diagnostics)
                for key, item in value.items()}
    if isinstance(value, (tuple, list)):
        return [_walk(item, diagnostics) for item in value]
    return value
