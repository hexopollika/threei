"""Transient PSF exclusion attached to the source image's Vispy transform."""
from typing import Any

import numpy as np
from vispy.scene.visuals import Line, Mesh

from threei.ui.masks.target import exclusion_t
from threei.ui.psf.visual_cleanup import release


class exclusion_visual_t:
    def __init__(self, viewer):
        self._viewer = viewer
        self._nodes: list[Any] = []

    def show(self, layer, exclusion: exclusion_t, visible: bool) -> bool:
        self.clear()
        if tuple(layer.data.shape) != exclusion.shape:
            return False
        canvas = self._viewer.window._qt_viewer.canvas
        visual = canvas.layer_to_visual.get(layer)
        parent = getattr(visual, 'node', None)
        if parent is None:
            return False
        mask = exclusion.mask
        theta = np.linspace(0, 2*np.pi, 129)
        angle = np.radians(mask.angle_deg)
        u, v = mask.radius_yx[1]*np.cos(theta), mask.radius_yx[0]*np.sin(theta)
        outline = np.column_stack((mask.center_yx[1]+u*np.cos(angle)-v*np.sin(angle),
                                   mask.center_yx[0]+u*np.sin(angle)+v*np.cos(angle))).astype(np.float32)
        vertices = np.vstack((np.array(mask.center_yx[::-1], dtype=np.float32), outline))
        faces = np.column_stack((np.zeros(128, dtype=np.uint32),
                                 np.arange(1, 129, dtype=np.uint32),
                                 np.arange(2, 130, dtype=np.uint32)))
        try:
            fill = Mesh(vertices=vertices, faces=faces, color=(0, 1, 1, .18), parent=parent)
            self._nodes.append(fill)
            line = Line(pos=outline, color=(0, 1, 1, 1), width=2, method='agg',
                        connect='strip')
            line.parent = parent
            self._nodes.append(line)
            for order, node in enumerate(self._nodes, 1):
                node.order = order
                node.set_gl_state('translucent', depth_test=False)
            self.set_visible(visible)
        except Exception:
            self.clear()
            raise
        return True

    def set_visible(self, visible: bool):
        for node in self._nodes:
            node.visible = visible
            node.update()

    def clear(self):
        release(self._viewer, self._nodes)

    def dispose(self):
        self.clear()
