"""Release PSF-owned scene nodes through napari's GPU cleanup boundary."""
from typing import Any

from qtpy.compat import isalive


def _detach(nodes: list[Any]) -> None:
    for node in nodes:
        node.parent = None
    nodes.clear()


def release(viewer, nodes: list[Any]) -> None:
    if not nodes:
        return
    # Drop the loop's last node reference before napari collects GPU resources.
    _detach(nodes)
    canvas = viewer.window._qt_viewer.canvas
    if isalive(canvas.native):
        # Same collect/finish/update ordering as removal of a napari layer.
        canvas._clean_and_update_scenegraph()
