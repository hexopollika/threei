"""Internal Vispy raster overlay; parent image owns transform and visibility."""
from __future__ import annotations
import numpy as np

class highlight_visual_owner_t:
    def __init__(self, viewer, layer):
        self.viewer = viewer
        self.layer = layer
        self.node = None
        self._classes = None
        self._opacity_event = getattr(getattr(layer, "events", None), "opacity", None)
        if self._opacity_event is not None:
            self._opacity_event.connect(self._on_opacity)

    def sync(self, classes, origin):
        self._classes = classes
        qt_viewer = getattr(getattr(self.viewer, "window", None), "_qt_viewer", None)
        canvas = getattr(qt_viewer, "canvas", None)
        mapping = getattr(canvas, "layer_to_visual", getattr(qt_viewer, "layer_to_visual", {}))
        parent = getattr(mapping.get(self.layer), "node", None)
        if parent is None:
            return False
        from vispy.scene.visuals import Image
        from vispy.visuals.transforms import STTransform
        rgba = self._rgba(classes)
        if self.node is None:
            self.node = Image(rgba, interpolation="nearest", method="subdivide", parent=parent)
            self.node.set_gl_state("translucent", depth_test=False)
            self.node.order = 0.1
        else:
            self.node.parent = parent
            self.node.set_data(rgba)
        self.node.transform = STTransform(translate=(float(origin[1]), float(origin[0]), 0))
        self.node.visible = True
        return True

    def _rgba(self, classes):
        palette = np.array([[0, 0, 0, 0], [1.0, 0.48, 0.08, 0.38],
                            [0.70, 0.25, 0.90, 0.40], [1.0, 0.90, 0.10, 0.30]], dtype=np.float32)
        palette[:, 3] *= float(getattr(self.layer, "opacity", 1.0))
        return palette[classes]

    def _on_opacity(self, _event=None):
        if self.node is not None and self._classes is not None:
            self.node.set_data(self._rgba(self._classes))

    def cleanup(self):
        if self._opacity_event is not None:
            self._opacity_event.disconnect(self._on_opacity)
            self._opacity_event = None
        if self.node is not None:
            self.node.parent = None
            self.node = None
        self._classes = None
