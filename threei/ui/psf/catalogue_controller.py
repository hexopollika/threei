"""Viewer-owned Gaia request state with source and late-result guards."""
from functools import partial
from weakref import WeakKeyDictionary
from collections.abc import Callable

from threei.ui.psf.qt_cleanup import disconnect

from threei.analysis.gaia import client_t
from threei.operation import operation_cancelled_t
from threei.processing.compute_manager import compute_manager_t
from threei.ui.common.operation_manager import job_t, operation_manager_t, submit
from threei.ui.psf.catalogue_task import request_t, result_t, run
from threei.ui.psf.catalogue_widgets import catalogue_panel_widgets_t


class catalogue_controller_t:
    def __init__(self, viewer, ui: catalogue_panel_widgets_t, on_changed: Callable[[], None]):
        self._on_changed = on_changed
        self.viewer = viewer
        self.ui = ui
        self.client = client_t()
        self._bank = WeakKeyDictionary()
        self._manager = compute_manager_t(max_workers=1)
        self._source = None
        self._key = None
        self._generation = 0
        self._disposed = False
        self._busy = False
        self.result: result_t | None = None
        ui.refresh.clicked.connect(self.refresh)
        self.sync_source(None)

    @staticmethod
    def _source_key(layer):
        if layer is None:
            return None
        return (id(layer), id(layer.data), str(layer.metadata.get("fits_path", "")),
                layer.metadata.get("fits_hdu_index"))

    def sync_source(self, layer):
        if self._disposed:
            return
        key = self._source_key(layer)
        if key != self._key:
            self._generation += 1
            owner = operation_manager_t.get(self.viewer)
            if owner is not None:
                owner.cancel_for(self._manager)
            self._source = layer
            self._key = key
            saved = self._bank.get(layer) if layer is not None else None
            self.result = saved[1] if saved is not None and saved[0] == key else None
            self._busy = False
            self.ui.status.setToolTip("")
            self.ui.status.setText("Not requested" if layer is not None else "Select a source FITS")
            self.ui.geometry.setText("Geometry: not inspected")
            if self.result is not None:
                self._show_result()
        self.ui.refresh.setEnabled(layer is not None and not self._busy)

    def snapshot(self) -> result_t | None:
        return self.snapshot_for(self._source)

    def snapshot_for(self, layer) -> result_t | None:
        if self._disposed or layer is None or layer not in self.viewer.layers:
            return None
        key = self._source_key(layer)
        if layer is self._source:
            return self.result if not self._busy and key == self._key else None
        saved = self._bank.get(layer)
        return saved[1] if saved is not None and saved[0] == key else None

    def refresh(self, *_args):
        self._start(True)

    def _start(self, refresh: bool):
        if self._disposed or self._busy:
            return
        layer = self._source
        if layer is None or layer not in self.viewer.layers:
            return
        self._generation += 1
        generation = self._generation
        self._key = self._source_key(layer)
        key = self._key
        request = request_t(str(layer.metadata["fits_path"]), int(layer.metadata["fits_hdu_index"]), refresh)
        self._busy = True
        self._on_changed()
        self.ui.refresh.setEnabled(False)
        self.ui.status.setText("Requesting Gaia DR3…" if refresh else "Loading Gaia DR3 (cache or server)…")
        submit(self.viewer, self._manager, job_t(
            key="psf-gaia", title="Gaia DR3 catalogue", task=partial(run, request, self.client),
            on_result=partial(self._on_result, generation, key),
            on_error=partial(self._on_error, generation, key), modal=False))

    def _current(self, generation, key) -> bool:
        return (not self._disposed and generation == self._generation and key == self._key
                and self._source is not None and self._source in self.viewer.layers
                and self._source_key(self._source) == key)

    def _on_result(self, generation, key, result: result_t):
        if not self._current(generation, key):
            return
        self._busy = False
        self.result = result
        self._bank[self._source] = (key, result)
        self.ui.refresh.setEnabled(True)
        self._show_result()
        self._on_changed()

    def accept(self, layer, result: result_t):
        """Bind an acquisition after the caller validates its source snapshot."""
        key = self._source_key(layer)
        self._bank[layer] = (key, result)
        if layer is self._source:
            self.result = result
            self._show_result()

    def _show_result(self):
        result = self.result
        if result is None:
            return
        catalogue = result.catalogue.catalogue
        origin = "Cache (server not checked)" if result.catalogue.cached else "Received from Gaia"
        self.ui.status.setText(f"{origin}: {len(catalogue.sources)} sources in field.\n"
                               f"Retrieved: {catalogue.retrieved_utc}")
        self.ui.status.setToolTip(catalogue.endpoint + "\n" + catalogue.query)
        self.ui.geometry.setText(
            f"Geometry: {len(result.geometry.sections)} sections.\n"
            "Header coordinates; star matching and registration not performed.")

    def _on_error(self, generation, key, error):
        if not self._current(generation, key):
            return
        self._busy = False
        self.ui.refresh.setEnabled(True)
        if isinstance(error, operation_cancelled_t):
            text = "Gaia request cancelled."
        else:
            text = f"Gaia catalogue unavailable: {error}"
        if self.result is not None:
            self._show_result()
            text += "\nPrevious catalogue retained.\n" + self.ui.status.text()
        self.ui.status.setText(text)
        self._on_changed()

    @property
    def has_unsettled_work(self) -> bool:
        return self._busy or self._manager.has_unsettled_work

    def reset(self):
        if self.has_unsettled_work:
            raise ValueError("Wait for Gaia before replacing catalogue state")
        self._generation += 1
        self._bank.clear()
        self.result = None
        self._source = self._key = None
        self.ui.status.setText("Not requested")
        self.ui.geometry.setText("Geometry: not inspected")

    def cleanup(self):
        if self._disposed:
            return
        self._disposed = True
        self._generation += 1
        owner = operation_manager_t.get(self.viewer)
        if owner is not None:
            owner.cancel_for(self._manager)
        disconnect(self.ui.refresh, 'clicked', self.refresh)
        self.client.cleanup()
        self._bank.clear()
        self._manager.shutdown(wait=False)
        self.result = None
        self._source = None
        self._key = None
