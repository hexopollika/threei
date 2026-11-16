"""Authoritative reference/output state shared with read-only ROI consumers."""
from collections.abc import Callable

from threei.processing import normalized_sr_output_mode


class context_t:
    def __init__ (self) -> None:
        self._reference_layer: object | None = None
        self._output_mode = normalized_sr_output_mode (None)
        self._roi_radius_lr = 256
        self._callbacks: list[Callable[[], None]] = []
        self._disposed = False

    @property
    def reference_layer (self) -> object | None:
        return self._reference_layer

    @property
    def output_mode (self) -> str:
        return self._output_mode

    @property
    def roi_radius_lr (self) -> int:
        return self._roi_radius_lr

    def set_reference_layer (self, layer: object | None) -> None:
        if self._disposed or layer is self._reference_layer:
            return
        self._reference_layer = layer
        self._changed ()

    def set_output_mode (self, value: object) -> None:
        output_mode = normalized_sr_output_mode (value)
        if self._disposed or output_mode == self._output_mode:
            return
        self._output_mode = output_mode
        self._changed ()

    def set_roi_radius_lr (self, value: int) -> None:
        value = min (4096, max (16, int (value)))
        if self._disposed or value == self._roi_radius_lr:
            return
        self._roi_radius_lr = value
        self._changed ()

    def add_changed_callback (self, callback: Callable[[], None]) -> None:
        if callback not in self._callbacks:
            self._callbacks.append (callback)

    def remove_changed_callback (self, callback: Callable[[], None]) -> None:
        if callback in self._callbacks:
            self._callbacks.remove (callback)

    def _changed (self) -> None:
        for callback in tuple (self._callbacks):
            callback ()

    def reference_roi (self, layer: object) -> tuple[float, float, float, float] | None:
        if self._disposed or layer is not self._reference_layer or self._output_mode != 'target_roi':
            return None
        center = getattr (layer, 'metadata', {}).get ('target_center_yx')
        if center is None:
            return None
        y, x = map (float, center)
        radius = self._roi_radius_lr
        return x-radius-.5, x+radius+.5, y-radius-.5, y+radius+.5

    def cleanup (self) -> None:
        self._disposed = True
        self._reference_layer = None
        self._callbacks.clear ()
