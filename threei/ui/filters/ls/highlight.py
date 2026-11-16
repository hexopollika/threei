"""Viewer-scoped MAGS highlights and portable Layer Bundle snapshots."""
from __future__ import annotations
import base64
from dataclasses import dataclass
import zlib
import numpy as np
from threei.ui.common.viewer_component_base import viewer_component_t
from threei.ui.filters.ls.highlight_visual import highlight_visual_owner_t

@dataclass(slots=True)
class _record_t:
    layer: object
    classes: np.ndarray
    origin: tuple[int, int]
    visual: highlight_visual_owner_t

class mags_highlight_manager_t(viewer_component_t):
    def __init__(self, viewer):
        self.viewer = viewer
        self._records: dict[int, _record_t] = {}
        self._disposed = False
        self._updating: set[int] = set()
        events = getattr(getattr(viewer, "layers", None), "events", None)
        self._removed = getattr(events, "removed", None)
        if self._removed is not None:
            self._removed.connect(self._on_removed)
        window = getattr(getattr(viewer, "window", None), "_qt_window", None)
        self._destroyed = getattr(window, "destroyed", None)
        if self._destroyed is not None:
            self._destroyed.connect(self._on_destroyed)

    def sync(self, layer, classes, window=None):
        if self._disposed:
            return
        if classes is None:
            self.remove(layer)
            return
        classes = np.asarray(classes)
        if classes.ndim != 2 or classes.dtype != np.uint8 or np.any(classes > 3):
            raise ValueError("Invalid MAGS highlight classes")
        origin = (0, 0) if window is None else (int(window[0]), int(window[2]))
        shape = np.shape(layer.data)
        if len(shape) != 2 or min(origin) < 0 or any(o+s > n for o, s, n in zip(origin, classes.shape, shape)):
            raise ValueError("MAGS highlight lies outside its result image")
        record = self._records.get(id(layer))
        if record is None:
            record = _record_t(layer, classes.copy(), origin, highlight_visual_owner_t(self.viewer, layer))
            self._records[id(layer)] = record
            event = getattr(getattr(layer, "events", None), "data", None)
            if event is not None:
                event.connect(self._on_data)
        else:
            record.classes, record.origin = classes.copy(), origin
        record.visual.sync(record.classes, record.origin)

    def remove(self, layer):
        record = self._records.pop(id(layer), None)
        if record is not None:
            event = getattr(getattr(layer, "events", None), "data", None)
            if event is not None:
                event.disconnect(self._on_data)
            record.visual.cleanup()

    def begin_update(self, layer):
        if layer is not None:
            self._updating.add(id(layer))

    def end_update(self, layer):
        self._updating.discard(id(layer))

    def _on_data(self, event):
        if id(event.source) not in self._updating:
            self.remove(event.source)

    def _on_removed(self, event):
        self.remove(event.value)

    def _on_destroyed(self, _event=None):
        self._destroyed = None
        self.cleanup()

    def cleanup(self):
        if self._disposed:
            return
        self._disposed = True
        for record in tuple(self._records.values()):
            self.remove(record.layer)
        if self._removed is not None:
            self._removed.disconnect(self._on_removed)
            self._removed = None
        if self._destroyed is not None:
            self._destroyed.disconnect(self._on_destroyed)
            self._destroyed = None
        self.dispose()

    def dispose(self):
        if not self._disposed:
            self.cleanup()
        super().dispose()

    def layer_bundle_snapshot_for_layer(self, layer):
        record = self._records.get(id(layer))
        if record is None:
            return None
        return {"version": 1, "shape": list(record.classes.shape), "origin_yx": list(record.origin),
                "classes_zlib": base64.b64encode(zlib.compress(record.classes.tobytes())).decode("ascii")}

    def restore_layer_bundle_snapshot(self, layer, payload):
        if payload.get("version") != 1:
            raise ValueError("Unsupported MAGS highlight snapshot version")
        shape = tuple(int(v) for v in payload["shape"])
        origin = tuple(int(v) for v in payload["origin_yx"])
        image_shape = np.shape(layer.data)
        if len(shape) != 2 or len(origin) != 2 or len(image_shape) != 2 or min(shape) <= 0 or min(origin) < 0:
            raise ValueError("Invalid MAGS highlight snapshot geometry")
        if any(o+s > n for o, s, n in zip(origin, shape, image_shape)):
            raise ValueError("MAGS highlight snapshot exceeds the image")
        expected = shape[0] * shape[1]
        decoder = zlib.decompressobj()
        raw = decoder.decompress(base64.b64decode(payload["classes_zlib"], validate=True), expected+1)
        if len(raw) != expected or not decoder.eof or decoder.unused_data:
            raise ValueError("Invalid MAGS highlight snapshot data")
        classes = np.frombuffer(raw, dtype=np.uint8).reshape(shape)
        self.sync(layer, classes, (origin[0], origin[0]+shape[0], origin[1], origin[1]+shape[1]))
