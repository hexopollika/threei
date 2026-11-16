# Copyright (c) 2026 Sattarov T.N.
# Licensed under the MIT License
from __future__ import annotations

from math import isfinite
from typing import Any

import numpy as np


SKIP = object()


def json_safe(value: Any):
    if value is None or isinstance(value, (bool, str)):
        return value
    if isinstance(value, (int, np.integer)):
        return int(value)
    if isinstance(value, (float, np.floating)):
        parsed = float(value)
        return parsed if isfinite(parsed) else None
    if isinstance(value, np.ndarray):
        return json_safe(value.tolist())
    if isinstance(value, tuple):
        return _json_safe_list(value)
    if isinstance(value, list):
        return _json_safe_list(value)
    if isinstance(value, dict):
        result = {}
        for key, item in value.items():
            safe_item = json_safe(item)
            if safe_item is SKIP:
                continue
            result[str(key)] = safe_item
        return result
    return SKIP


def json_safe_mapping(value: Any) -> dict:
    safe_value = json_safe(value)
    return safe_value if isinstance(safe_value, dict) else {}


def _json_safe_list(values) -> list:
    result = []
    for item in values:
        safe_item = json_safe(item)
        if safe_item is SKIP:
            continue
        result.append(safe_item)
    return result


__all__ = [
    "SKIP",
    "json_safe",
    "json_safe_mapping",
]
