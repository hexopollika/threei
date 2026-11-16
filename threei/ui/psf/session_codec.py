"""Typed PSF JSON metadata and separate numeric NPY assets; versioning belongs to session."""
from dataclasses import fields, is_dataclass
from functools import lru_cache
import math
from types import UnionType
from typing import Any, Literal, Union, cast, get_args, get_origin, get_type_hints
from uuid import uuid4

import numpy as np


def encode(value: Any, arrays: dict[str, np.ndarray]) -> Any:
    if isinstance(value, np.ndarray):
        if value.dtype.kind not in 'bifu' or value.ndim != 2:
            raise ValueError('PSF arrays must be real numeric 2D arrays')
        key = str(uuid4())
        arrays[key] = value
        return {'array': key, 'shape': list(value.shape), 'dtype': str(value.dtype)}
    if is_dataclass(value) and not isinstance(value, type):
        return {field.name: encode(getattr(value, field.name), arrays) for field in fields(value)}
    if isinstance(value, tuple):
        return [encode(item, arrays) for item in value]
    if isinstance(value, (float, np.floating)):
        number = float(value)
        return number if math.isfinite(number) else {'float': str(number)}
    if isinstance(value, np.integer):
        return int(value)
    if value is None or type(value) in (str, int, bool):
        return value
    raise ValueError('Unsupported PSF session value')


@lru_cache(maxsize=None)
def _hints(expected):
    return get_type_hints(expected)


def decode(value: Any, expected: Any, arrays: dict[str, np.ndarray], used: set[str]) -> Any:
    """Types come exclusively from the local schema, never from the archive."""
    origin, args = get_origin(expected), get_args(expected)
    if origin in (Union, UnionType):
        for option in args:
            try:
                return decode(value, option, arrays, used)
            except (ValueError, TypeError, KeyError):
                pass
        raise ValueError('Invalid optional PSF value')
    if expected is type(None):
        if value is not None:
            raise ValueError('Expected absent PSF value')
        return None
    if expected is np.ndarray:
        if not isinstance(value, dict) or set(value) != {'array', 'shape', 'dtype'}:
            raise ValueError('Invalid PSF array reference')
        key = value['array']
        if not isinstance(key, str) or key not in arrays:
            raise ValueError('Missing PSF array')
        array = arrays[key]
        if (array.ndim != 2 or array.dtype.kind not in 'bifu'
                or list(array.shape) != value['shape'] or str(array.dtype) != value['dtype']):
            raise ValueError('Invalid PSF array shape/dtype')
        used.add(key)
        # A read-only view protects the result without changing the caller's array.
        result = array.view()
        result.setflags(write=False)
        return result
    if isinstance(expected, type) and is_dataclass(expected):
        if not isinstance(value, dict) or set(value) != {field.name for field in fields(expected)}:
            raise ValueError('Invalid PSF record fields')
        hints = _hints(expected)
        return expected(**{name: decode(item, hints[name], arrays, used) for name, item in value.items()})
    if origin is tuple:
        if not isinstance(value, list):
            raise ValueError('Invalid PSF sequence')
        if len(args) == 2 and args[1] is Ellipsis:
            return tuple(decode(item, args[0], arrays, used) for item in value)
        if len(value) != len(args):
            raise ValueError('Invalid PSF tuple length')
        return tuple(decode(item, kind, arrays, used) for item, kind in zip(value, args))
    if origin is Literal:
        if value not in args:
            raise ValueError('Unknown PSF enum')
        return value
    if expected is float:
        if isinstance(value, dict) and set(value) == {'float'} and value['float'] in ('nan', 'inf', '-inf'):
            return float(value['float'])
        if type(value) not in (int, float):
            raise ValueError('Invalid PSF number')
        return float(cast(float, value))
    if expected in (str, bool, int) and type(value) is expected:
        return value
    raise ValueError('Invalid PSF value type')
