"""One full-source diagnostic per LS controller; invalidation never waits for compute."""
from __future__ import annotations

from threading import Lock
from threei.processing.ls.mags_forward import compute_forward_diagnostic, present_diagnostic

class runtime_t:
    def __init__(self):
        self._state_lock = Lock()
        self._compute_lock = Lock()
        self._source = None
        self._key = None
        self._diagnostic = None
        self._generation = 0

    def invalidate(self):
        with self._state_lock:
            self._generation += 1
            self._source = self._key = self._diagnostic = None

    def compute(self, request, analysis, presentation, backend):
        key = (request.center_yx, request.angle_deg, request.order, analysis, str(backend))
        with self._compute_lock:
            with self._state_lock:
                generation = self._generation
                diagnostic = self._diagnostic if self._source is request.image and key == self._key else None
            if diagnostic is None:
                diagnostic = compute_forward_diagnostic(request, analysis, backend)
                for array in (diagnostic.classic, diagnostic.classes, diagnostic.source, diagnostic.ghost):
                    array.flags.writeable = False
                with self._state_lock:
                    if generation == self._generation:
                        self._source, self._key, self._diagnostic = request.image, key, diagnostic
        return present_diagnostic(diagnostic, presentation, request.output_window_yx)

    def cleanup(self):
        self.invalidate()
