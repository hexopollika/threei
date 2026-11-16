# Copyright (c) 2026 Sattarov T.N.
# Licensed under the MIT License
from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

import numpy as np


@dataclass (slots = True)
class derived_image_compute_request_t:
    base_layer: object
    preview_size: int
    seq: int = 0
    payload: dict | None = None

    def value (self, key: str, default = None):
        if str (key) == "base_layer":
            return self.base_layer
        if str (key) == "preview_size":
            return int (self.preview_size)
        if str (key) == "seq":
            return int (self.seq)
        payload = self.payload if isinstance (self.payload, dict) else {}
        return payload.get (key, default)

    def get (self, key: str, default = None):
        return self.value (key, default)

    def __getitem__ (self, key: str):
        sentinel = object ()
        value = self.value (key, sentinel)
        if value is sentinel:
            raise KeyError (str (key))
        return value


@dataclass (slots = True)
class derived_image_compute_result_t:
    image: np.ndarray
    mode: str
    preview_window: tuple [int, int, int, int] | None
    seq: int
    extras: dict | None = None

    def get (self, key: str, default = None):
        if str (key) == "image":
            return self.image
        if str (key) == "mode":
            return self.mode
        if str (key) == "preview_window":
            return self.preview_window
        if str (key) == "seq":
            return self.seq
        extras = self.extras if isinstance (self.extras, dict) else {}
        return extras.get (key, default)


@dataclass (slots = True)
class derived_image_runtime_state_t:
    latest_request: derived_image_compute_request_t | None = None
    latest_request_seq: int = 0
    latest_full_applied_seq: int = 0
    latest_preview_window: tuple [int, int, int, int] | None = None
    latest_preview_source_layer_key: str = ""
    output_layer_created_from_windowed_result: bool = False


@dataclass (slots = True, frozen = True)
class derived_image_contrast_context_t:
    source_layer: object
    image: np.ndarray
    result: derived_image_compute_result_t


class derived_image_request_payload_t (Protocol):
    def to_payload (self) -> dict:
        ...


def _payload_mapping_from (payload: dict | derived_image_request_payload_t) -> dict:
    if isinstance (payload, dict):
        return dict (payload)
    to_payload = getattr (payload, "to_payload", None)
    if callable (to_payload):
        built_payload = to_payload ()
        if isinstance (built_payload, dict):
            return dict (built_payload)
    raise TypeError ("filter payload must be dict or provide to_payload() -> dict")
