"""Adapt the plugin's optional host contract to the viewer operation manager."""
from functools import partial
from time import sleep
from qtpy.QtCore import QEventLoop
from qtpy.QtWidgets import QApplication
from threei.processing.compute_manager import compute_manager_t

from threei.operation import checkpoint, operation_cancelled_t, begin_commit
from threei.ui.common.operation_manager import job_t, submit, operation_manager_t
from threei.ui.common.viewer_component_base import viewer_component_t
from threei.ui.super_resolution.task_runner import import_napari_fits_hdu
from .batch import fits_batch_dialog_t


class fits_host_t(viewer_component_t):
    def __init__(self, viewer):
        self.viewer = viewer
        self.plugin = import_napari_fits_hdu()
        self._disposed = False
        self._opening = False
        self._batch: fits_batch_dialog_t | None = None
        self.compute_manager = compute_manager_t(max_workers=1)
        if self.plugin is not None:
            self.plugin.set_operation_host(viewer, self)
            self.plugin.setup_viewer(viewer)
        viewer.window._qt_window.destroyed.connect(self.cleanup)

    def submit(self, request) -> None:
        if self._disposed:
            return
        submit(self.viewer, self.compute_manager, job_t(
            request.key, request.title, partial(self._run, request),
            request.apply, partial(self._fail, request), request.modal,
        ))

    def _run(self, request):
        assert self.plugin is not None
        with self.plugin.operation_scope(checkpoint, commit=begin_commit):
            return request.work()

    @staticmethod
    def _fail(request, error):
        if isinstance(error, operation_cancelled_t):
            request.cancel()
        else:
            request.fail(error)

    def open(self, paths, kwargs):
        if self._opening:
            raise RuntimeError("A FITS import is already running in this window")
        if self.plugin is None:
            raise RuntimeError("napari-fits-hdu is not available")
        self._opening = True
        dialog = fits_batch_dialog_t(self.viewer, self.plugin, paths, kwargs)
        self._batch = dialog
        try:
            dialog.execute(dialog.prepare)
            return dialog.layers
        finally:
            self._opening = False
            self._batch = None
            if not self._disposed:
                dialog.deleteLater()

    def settle(self, checkpoint=None) -> None:
        owner = operation_manager_t.get(self.viewer)
        if owner is not None:
            owner.cancel_for(self.compute_manager)
        while self.compute_manager.has_unsettled_work:
            if checkpoint is not None:
                checkpoint("Waiting for FITS reads to stop…")
            else:
                QApplication.processEvents(QEventLoop.ProcessEventsFlag.ExcludeUserInputEvents)
            sleep(0.01)

    def cleanup(self, *_args):
        if self._disposed:
            return
        self._disposed = True
        if self._batch is not None:
            self._batch.dispose()
        owner = operation_manager_t.get(self.viewer)
        if owner is not None:
            owner.cancel_for(self.compute_manager)
        self.compute_manager.shutdown(wait=True)
        if self.plugin is not None:
            self.plugin.cleanup_viewer(self.viewer)
        type(self).clear(self.viewer)
