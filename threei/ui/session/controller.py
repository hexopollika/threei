"""File actions and lifecycle for self-contained workspace sessions."""

from __future__ import annotations

from pathlib import Path
from functools import partial
from tempfile import TemporaryDirectory
from napari import Viewer
from qtpy.QtWidgets import QFileDialog, QMenu, QMessageBox
from qtpy.QtGui import QAction  # pyright: ignore[reportPrivateImportUsage]
from napari.utils.notifications import show_error, show_info

from threei.ui.common.viewer_component_base import viewer_component_t
from threei.ui.session.codec import read_session, write_session
from threei.ui.fits_loading.host import fits_host_t
from threei.ui.common.operation_dialog import operation_dialog_t
from threei.ui.session.workspace import capture, restore, validate, restore_visuals
from threei.ui.session.replacement import replacement_t, wait_for_idle
from threei.ui.super_resolution.controller import super_resolution_panel_controller_t
from threei.ui.psf import session as psf_session


class session_controller_t(viewer_component_t):
    FILE_FILTER = "3i Session (*.3isession)"

    def __init__(self, viewer: Viewer):
        self.viewer = viewer
        self._assets = None
        self._source_readers = ()
        self._operation: operation_dialog_t | None = None
        self._actions = []
        self._disposed = False
        window = viewer.window._qt_window
        self._window = window
        window.destroyed.connect(self._on_destroyed)
        menus = [
            action.menu()
            for action in window.menuBar().actions()
            if action.text().replace("&", "").lower() == "file"
        ]
        menu = menus[0] if menus else window.menuBar().addMenu("File")
        if not isinstance(menu, QMenu):
            raise RuntimeError("The workspace File menu is unavailable")
        self._menu = menu
        for title, callback in (
            ("Save Session...", self._save_action),
            ("Open Session...", self._open_action),
        ):
            action = QAction(title, window)
            action.triggered.connect(callback)
            self._menu.addAction(action)
            self._actions.append(action)

    def save_session(self, path, *, interactive: bool = False):
        if self._operation is not None:
            raise RuntimeError("A session operation is already in progress")
        if interactive:
            dialog = operation_dialog_t(self._window, "Save session")
            self._operation = dialog
            try:
                succeeded = dialog.execute(partial(self._prepare_save, path, dialog))
            finally:
                self._operation = None
                dialog.deleteLater()
            if not succeeded:
                return False
        else:
            wait_for_idle(self.viewer, None)
            state, arrays, sources = capture(self.viewer)
            validate(state, arrays, sources)
            write_session(path, state, arrays, sources)
        show_info(f"Saved session: {Path(path).name}")
        return True

    def _prepare_save(self, path, dialog):
        wait_for_idle(self.viewer, dialog.checkpoint)
        # The modal parent is frozen; retain arrays instead of copying GBs in the UI thread.
        state, arrays, sources = capture(
            self.viewer, copy_arrays=False, checkpoint=dialog.checkpoint
        )
        validate(state, arrays, sources)
        return partial(
            write_session, path, state, arrays, sources, control=dialog.control
        )

    @staticmethod
    def _read_validated(path, asset_directory, control):
        payload = read_session(path, asset_directory, control=control)
        manifest, arrays, sources = payload
        control.report("Checking processing dependencies…")
        validate(manifest["state"], arrays, sources)
        control.check()
        return payload

    def open_session(self, path, *, interactive: bool = False):
        if self._operation is not None:
            raise RuntimeError("A session operation is already in progress")
        assets = TemporaryDirectory(prefix="threei_session_")
        transferred = False
        try:
            if interactive:
                dialog = operation_dialog_t(self._window, "Open session")
                self._operation = dialog
                try:
                    succeeded = dialog.execute(
                        partial(self._prepare_open, path, assets.name, dialog),
                        partial(self._restore_loaded, assets, dialog),
                    )
                    if not succeeded:
                        return None
                    loaded = dialog.result_value
                finally:
                    self._operation = None
                    dialog.deleteLater()
            else:
                payload = read_session(path, assets.name)
                loaded = self._restore_loaded(assets, None, payload)
            transferred = True
            show_info(f"Opened session: {Path(path).name}")
            return loaded
        finally:
            if not transferred:
                assets.cleanup()

    def _prepare_open(self, path, asset_directory, dialog):
        return partial(self._read_validated, path, asset_directory, dialog.control)

    def _restore_loaded(self, assets, dialog, payload):
        manifest, arrays, sources = payload
        validate(manifest["state"], arrays, sources)
        checkpoint = dialog.checkpoint if dialog is not None else None
        recovery = dialog.recovery_checkpoint if dialog is not None else None
        wait_for_idle(self.viewer, checkpoint)
        previous = replacement_t(self.viewer)
        if checkpoint is not None:
            checkpoint("Replacing current session…")
        with previous:
            try:
                previous.clear()
                layers = restore(self.viewer, manifest["state"], arrays, sources, checkpoint=checkpoint)
                previous.restore_docks()
                restore_visuals(self.viewer, manifest["state"], layers, checkpoint, arrays=arrays)
                wait_for_idle(self.viewer, checkpoint)
                if checkpoint is not None:
                    checkpoint("Finishing session…")
            except Exception:
                fits_host = fits_host_t.get(self.viewer)
                if fits_host is not None:
                    fits_host.settle(recovery)
                previous.rollback(recovery)
                raise
        old_assets = self._assets
        self._assets = assets
        sr = super_resolution_panel_controller_t.get(self.viewer)
        if sr is None:
            raise RuntimeError("Restored workspace is missing MFSR")
        self._source_readers = (sr.sr_manager.compute_manager, *psf_session.source_readers(self.viewer))
        if old_assets is not None:
            old_assets.cleanup()
        return self.viewer

    def _confirm_replace(self) -> bool:
        if not self.viewer.layers:
            return True
        prompt = QMessageBox(self._window)
        prompt.setWindowTitle("Open session")
        prompt.setText("Opening a session will replace the current workspace. Save it first?")
        save = prompt.addButton("Save and open", QMessageBox.ButtonRole.AcceptRole)
        discard = prompt.addButton("Open without saving", QMessageBox.ButtonRole.DestructiveRole)
        cancel = prompt.addButton("Cancel", QMessageBox.ButtonRole.RejectRole)
        prompt.setDefaultButton(save)
        prompt.setEscapeButton(cancel)
        prompt.exec()
        clicked = prompt.clickedButton()
        if clicked is save:
            return self._save_action()
        return clicked is discard

    def _save_action(self, *_args):
        path, _ = QFileDialog.getSaveFileName(
            self._window, "Save Session", "", self.FILE_FILTER
        )
        if not path:
            return False
        if not path.lower().endswith(".3isession"):
            path += ".3isession"
        try:
            return self.save_session(path, interactive=True)
        except Exception as exc:
            show_error(f"Could not save session: {exc}")
            return False

    def _open_action(self, *_args):
        path, _ = QFileDialog.getOpenFileName(
            self._window, "Open Session", "", self.FILE_FILTER
        )
        if not path:
            return
        try:
            if self._confirm_replace():
                self.open_session(path, interactive=True)
        except Exception as exc:
            show_error(f"Could not open session: {exc}")

    def _on_destroyed(self, *_args):
        self._window = None
        self.cleanup()

    def cleanup(self):
        if self._disposed:
            return
        self._disposed = True
        if self._operation is not None:
            self._operation.dispose()
        if self._window is not None:
            self._window.destroyed.disconnect(self._on_destroyed)
            for action in self._actions:
                action.triggered.disconnect()
                self._menu.removeAction(action)
        self._actions.clear()
        if self._assets is not None:
            for reader in self._source_readers:
                reader.shutdown(wait=True)
            self._source_readers = ()
            self._assets.cleanup()
            self._assets = None
        type(self).clear(self.viewer)

    def dispose(self):
        self.cleanup()
