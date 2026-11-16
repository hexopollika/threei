"""Ordered FITS import with one worker and at most one file prefetched."""
from functools import partial
from pathlib import Path

from qtpy.QtWidgets import QDialog
from napari.layers._source import layer_source

from threei.operation import operation_cancelled_t
from threei.ui.common.operation_dialog import operation_dialog_t


class fits_batch_dialog_t(operation_dialog_t):
    def __init__(self, viewer, plugin, paths, kwargs):
        super().__init__(viewer.window._qt_window, "Open FITS")
        self.viewer = viewer
        self.plugin = plugin
        self.paths = tuple(paths)
        self.kwargs = dict(kwargs)
        self.layers = []
        self._index = 0
        self._errors = []

    def prepare(self):
        return partial(self._read, 0)

    def _report(self, index, stage, completed=0, total=0, unit="HDUs"):
        name = Path(self.paths[index]).name
        title = f"File {index + 1} of {len(self.paths)}: {name}\n{stage}"
        if total > 0:
            self.control.report(title, completed, total, unit)
        else:
            self.control.report(title, index, len(self.paths), "files")

    def _read(self, index):
        self.control.check()
        with self.plugin.operation_scope(partial(self._report, index)):
            payload = self.plugin.read_fits(self.paths[index])
        self.control.check()
        return payload

    def _poll(self):
        if self._disposed:
            return
        self._refresh()
        if self._future is None or not self._future.done() or self._finishing:
            return
        self._finishing = True
        path = self.paths[self._index]
        current = self._future
        self._future = None
        try:
            self.control.check()
            payload = current.result()
            self.control.check()
            if self._index + 1 < len(self.paths):
                self._future = self._executor.submit(self._read, self._index + 1)
            for data, metadata, kind in payload:
                self.control.check()
                if kind != "image":
                    raise ValueError(f"Unsupported FITS layer type: {kind}")
                options = {**metadata, **self.kwargs}
                self._report(self._index, "Adding image…")
                with layer_source(path=path, reader_plugin="napari-fits-hdu"):
                    added = self.viewer.add_image(data, **options)
                self.layers.extend(added if isinstance(added, list) else [added])
                self.control.check()
        except operation_cancelled_t as exc:
            if not self._disposed:
                self._failed(exc)
            return
        except Exception as exc:
            self._errors.append(f"{Path(path).name}: {exc}")
        self._index += 1
        if self._index == len(self.paths):
            if self._errors:
                self._failed(ValueError("\n".join(self._errors)))
            else:
                self.succeeded = True
                self._running = False
                QDialog.accept(self)
            return
        self._finishing = False
        if self._future is None:
            self._future = self._executor.submit(self._read, self._index)
