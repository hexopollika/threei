# Copyright (c) 2026 Sattarov T.N.
# Licensed under the MIT License
from __future__ import annotations

from pathlib import Path
from functools import partial
from dataclasses import dataclass
from typing import Any, Callable

from napari.layers import Image

from threei.ui.common.viewer_component_base import viewer_component_t
from threei.ui.common.operation_dialog import operation_dialog_t
from threei.ui.layers.napari_layer_guard import napari_layer_insert_guard_t
from threei.ui.layer_bundle.codec import read_bundle, write_bundle
from threei.ui.layer_bundle.controller_registry import (
    restore_controllers,
    snapshot_controllers,
)
from threei.ui.layer_bundle.layer_snapshot import restore_layer, snapshot_layer
from threei.ui.observation.restoration import restore as restore_observation

try:
    from napari.utils.notifications import show_error, show_info
except Exception:

    def show_error(message: str):
        return None

    def show_info(message: str):
        return None


@dataclass
class _restore_checkpoint_t:
    viewer: Any
    protected_ids: set[int]
    callback: Callable[[str], None] | None

    def advance(self, stage: str) -> None:
        if self.callback is None:
            return
        before = {id(layer) for layer in self.viewer.layers}
        try:
            self.callback(stage)
        finally:
            # Qt may deliver unrelated computation results while the dialog yields.
            self.protected_ids.update(
                id(layer) for layer in self.viewer.layers if id(layer) not in before
            )


class layer_bundle_controller_t(viewer_component_t):
    FILE_FILTER = "Layer Bundle (*.3ilayer)"

    def __init__(self, viewer):
        self.viewer = viewer
        self._disposed = False
        self._operation: operation_dialog_t | None = None
        self._actions = []
        self._qt_window = None
        self._file_menu_owner = None
        self._install_actions()

    def cleanup(self) -> None:
        if self._disposed:
            return
        self._disposed = True
        if self._operation is not None:
            self._operation.dispose()
        type(self).clear(self.viewer)
        if self._qt_window is not None:
            try:
                self._qt_window.destroyed.disconnect(self._on_window_destroyed)
            except Exception:
                pass
        for action in self._actions:
            try:
                action.triggered.disconnect()
            except Exception:
                pass
            if self._file_menu_owner is not None:
                try:
                    self._file_menu_owner.removeAction(action)
                except Exception:
                    pass
        if self._qt_window is not None:
            installed = getattr(self._qt_window, "_layer_bundle_actions", None)
            if installed is not None and tuple(self._actions) == tuple(installed):
                try:
                    delattr(self._qt_window, "_layer_bundle_actions")
                except Exception:
                    pass
        self._actions.clear()

    def dispose(self, *_args) -> None:
        self.cleanup()

    def _on_window_destroyed(self, *_args) -> None:
        self._qt_window = None
        self._file_menu_owner = None
        self._actions.clear()
        self.cleanup()

    def save_active_layer_bundle(self, path, *, interactive: bool = False) -> bool:
        if self._operation is not None:
            raise RuntimeError("A layer bundle operation is already in progress")
        layer = getattr(self.viewer.layers.selection, "active", None)
        if not isinstance(layer, Image):
            show_error("Select an image layer before saving a layer bundle.")
            return False
        if interactive:
            dialog = operation_dialog_t(self._qt_window, "Save layer bundle")
            self._operation = dialog
            try:
                succeeded = dialog.execute(
                    partial(self._prepare_save, path, layer, dialog)
                )
            finally:
                self._operation = None
                dialog.deleteLater()
            if not succeeded:
                return False
        else:
            write_bundle(
                path,
                data=layer.data,
                layer=snapshot_layer(layer),
                controllers=snapshot_controllers(self.viewer, layer),
            )
        show_info(f"Saved layer bundle: {Path(path).name}")
        return True

    def _prepare_save(self, path, layer, dialog):
        dialog.checkpoint("Preparing layer…")
        # Capture together on the UI thread; modal editing protection keeps the buffer stable.
        data = layer.data
        layer_state = snapshot_layer(layer)
        controllers = snapshot_controllers(self.viewer, layer)
        return partial(
            write_bundle,
            path,
            data=data,
            layer=layer_state,
            controllers=controllers,
            control=dialog.control,
        )

    def open_layer_bundle(self, path, *, interactive: bool = False):
        if self._operation is not None:
            raise RuntimeError("A layer bundle operation is already in progress")
        if interactive:
            dialog = operation_dialog_t(self._qt_window, "Open layer bundle")
            self._operation = dialog
            try:
                succeeded = dialog.execute(
                    partial(self._prepare_open, path, dialog),
                    partial(self._restore_bundle, dialog.checkpoint),
                )
                if not succeeded:
                    return None
                layer = dialog.result_value
            finally:
                self._operation = None
                dialog.deleteLater()
        else:
            layer = self._restore_bundle(None, read_bundle(path))
        show_info(f"Opened layer bundle: {Path(path).name}")
        return layer

    @staticmethod
    def _prepare_open(path, dialog):
        return partial(read_bundle, path, control=dialog.control)

    def _restore_bundle(self, checkpoint, bundle):
        previous_layers = {id(layer) for layer in self.viewer.layers}
        boundary = _restore_checkpoint_t(self.viewer, previous_layers, checkpoint)
        selection = self.viewer.layers.selection
        previous_selection = (
            tuple(selection) if hasattr(selection, "__iter__") else None
        )
        with napari_layer_insert_guard_t(self.viewer):
            try:
                if checkpoint is not None:
                    boundary.advance("Restoring image…")
                layer = restore_layer(self.viewer, bundle.layer, bundle.data)
                if checkpoint is None:
                    restore_controllers(self.viewer, layer, bundle.controllers)
                else:
                    restore_controllers(
                        self.viewer,
                        layer,
                        bundle.controllers,
                        checkpoint=boundary.advance,
                    )
                self.viewer.layers.selection.active = layer
                self.viewer.reset_view()
                restore_observation(self.viewer, (layer,), boundary.advance if checkpoint is not None else None)
                if checkpoint is not None:
                    boundary.advance("Finishing layer…")
            except Exception:
                for added in reversed(tuple(self.viewer.layers)):
                    if id(added) not in previous_layers:
                        self.viewer.layers.remove(added)
                if previous_selection is not None:
                    selection.clear()
                    selection.update(
                        layer
                        for layer in previous_selection
                        if layer in self.viewer.layers
                    )
                raise
        self.viewer.layers.selection.active = layer
        self.viewer.reset_view()
        return layer

    def _install_actions(self) -> None:
        qt_window = getattr(getattr(self.viewer, "window", None), "_qt_window", None)
        if qt_window is None:
            return
        self._qt_window = qt_window
        qt_window.destroyed.connect(self._on_window_destroyed)
        existing = getattr(qt_window, "_layer_bundle_actions", None)
        if existing is not None:
            self._actions = list(existing)
            return
        try:
            from qtpy.QtGui import QAction  # pyright: ignore[reportPrivateImportUsage]
        except Exception:
            return
        file_menu = self._file_menu(qt_window)
        if file_menu is None:
            return
        self._file_menu_owner = file_menu
        save_action = QAction("Save Layer Bundle...", qt_window)
        save_action.triggered.connect(self._on_save_action)
        open_action = QAction("Open Layer Bundle...", qt_window)
        open_action.triggered.connect(self._on_open_action)
        try:
            file_menu.addSeparator()
            file_menu.addAction(save_action)
            file_menu.addAction(open_action)
        except Exception:
            return
        self._actions = [save_action, open_action]
        setattr(qt_window, "_layer_bundle_actions", tuple(self._actions))

    def _file_menu(self, qt_window):
        menu_bar = qt_window.menuBar()
        for action in menu_bar.actions():
            menu = action.menu()
            text = str(action.text() or "").replace("&", "").strip().lower()
            if text == "file":
                return menu
        return menu_bar.addMenu("File")

    def _on_save_action(self, *_args) -> None:
        path = self._save_path()
        if not path:
            return
        try:
            self.save_active_layer_bundle(path, interactive=True)
        except Exception as exc:
            show_error(f"Could not save layer bundle: {exc}")

    def _on_open_action(self, *_args) -> None:
        path = self._open_path()
        if not path:
            return
        try:
            self.open_layer_bundle(path, interactive=True)
        except Exception as exc:
            show_error(f"Could not open layer bundle: {exc}")

    def _save_path(self) -> str:
        try:
            from qtpy.QtWidgets import QFileDialog
        except Exception:
            return ""
        path, _selected_filter = QFileDialog.getSaveFileName(
            getattr(self.viewer.window, "_qt_window", None),
            "Save Layer Bundle",
            "",
            self.FILE_FILTER,
        )
        return self._with_bundle_suffix(path)

    def _open_path(self) -> str:
        try:
            from qtpy.QtWidgets import QFileDialog
        except Exception:
            return ""
        path, _selected_filter = QFileDialog.getOpenFileName(
            getattr(self.viewer.window, "_qt_window", None),
            "Open Layer Bundle",
            "",
            self.FILE_FILTER,
        )
        return str(path or "")

    @staticmethod
    def _with_bundle_suffix(path) -> str:
        text = str(path or "")
        if not text:
            return ""
        target = Path(text)
        if target.suffix.lower() != ".3ilayer":
            target = target.with_suffix(".3ilayer")
        return str(target)


__all__ = [
    "layer_bundle_controller_t",
]
