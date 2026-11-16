"""Transient candidate markers in source coordinates; no image or camera edits."""
from typing import Any

import numpy as np
from vispy.scene.visuals import Markers, Line
from vispy.visuals.transforms import MatrixTransform

from threei.source_geometry import geometry_t
from threei.processing.psf_models import star_fit_t
from threei.ui.psf.visual_cleanup import release


class stars_visual_t:
    def __init__(self, viewer):
        self._viewer = viewer
        self._nodes: list[Any] = []
        self._selection: Any = None
        self._positions = np.empty((0, 2), dtype=np.float32)
        self._selected = -1
        self._visible = True

    def show(self, layer, stars: tuple[star_fit_t, ...],
             shape: tuple[int, int], visible: bool, geometry: geometry_t | None = None) -> bool:
        self.clear()
        if tuple(layer.data.shape) != shape or len(shape) != 2:
            return False
        visual = self._viewer.window._qt_viewer.canvas.layer_to_visual.get(layer)
        parent = getattr(visual, 'node', None)
        if parent is None:
            return False
        self._positions = np.asarray([s.candidate_xy for s in stars], dtype=np.float32).reshape(-1, 2)
        if not np.all(np.isfinite(self._positions)):
            self.clear()
            return False
        if not stars:
            return True
        accepted = np.array([s.accepted for s in stars], dtype=bool)
        try:
            if geometry is not None and geometry.shape_yx == shape:
                points = []
                for section in geometry.sections:
                    x0, x1, y0, y1 = section.bounds_xy
                    a, b, c, d = (x0-.5, y0-.5), (x1-.5, y0-.5), (x1-.5, y1-.5), (x0-.5, y1-.5)
                    points.extend((a, b, b, c, c, d, d, a))
                if points:
                    node = Line(pos=np.asarray(points, dtype=np.float32), connect='segments',
                                color='#00DDFF', width=1)
                    node.parent = parent
                    self._nodes.append(node)
            for mask, symbol, color in ((accepted, 'disc', '#50FF80'),
                                         (~accepted, 'x', '#FF982F')):
                if not np.any(mask):
                    continue
                node = Markers(parent=parent, scaling='fixed')
                self._nodes.append(node)
                node.set_data(pos=self._positions[mask], symbol=symbol, size=16,
                              edge_width=2, edge_color=color, face_color='#00000000')
            self._selection = Markers(parent=parent, scaling='fixed')
            self._nodes.append(self._selection)
            for order, node in enumerate(self._nodes, 3):
                # The image visual uses pixel corners; candidate coordinates are centers.
                # Napari also maintains this child matrix on later layer transforms.
                node.transform = MatrixTransform()
                node.transform.translate((.5, .5, 0))
                node.order = order
                node.set_gl_state('translucent', depth_test=False)
            self.set_visible(visible)
        except Exception:
            self.clear()
            raise
        return True

    def select(self, row: int):
        self._selected = row if 0 <= row < len(self._positions) else -1
        if self._selection is None:
            return
        if self._selected >= 0:
            self._selection.set_data(pos=self._positions[row:row+1], symbol='square', size=24,
                                     edge_width=2, edge_color='#FFFF40', face_color='#00000000')
        self._selection.visible = self._visible and self._selected >= 0
        self._selection.update()

    def set_visible(self, visible: bool):
        self._visible = bool(visible)
        for node in self._nodes:
            node.visible = self._visible and (node is not self._selection or self._selected >= 0)
            node.update()

    def clear(self):
        self._selection = None
        self._positions = np.empty((0, 2), dtype=np.float32)
        self._selected = -1
        release(self._viewer, self._nodes)

    def dispose(self):
        self.clear()
