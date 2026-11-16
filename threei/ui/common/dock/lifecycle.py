"""Explicit removal of dynamic dock content after its controller is disposed."""
from napari import Viewer
from qtpy.QtWidgets import QDockWidget


def remove_dock(viewer: Viewer, dock: QDockWidget) -> None:
    content = dock.widget()
    viewer.window.remove_dock_widget(dock)
    if content is not None:
        content.deleteLater()
