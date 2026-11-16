"""Uniform-only movement of prepared preview vertices, without transform invalidation."""
from __future__ import annotations

import numpy as np
from vispy.visuals.transforms import BaseTransform
from vispy.visuals.transforms._util import arg_to_vec4


class translation_t(BaseTransform):
    # Deliberately retain this transform in chains (do not simplify to STTransform).
    # Only shader uniforms change during a drag, so the transform graph stays valid.
    glsl_map = "vec4 preview_move(vec4 p) { return vec4(p.xyz + $offset * p.w, p.w); }"
    glsl_imap = "vec4 preview_unmove(vec4 p) { return vec4(p.xyz - $offset * p.w, p.w); }"

    def __init__(self):
        super().__init__()
        self._offset = np.zeros(3, dtype=np.float32)
        self.set_delta((0.0, 0.0))

    def set_delta(self, delta_yx: tuple[float, float]) -> None:
        self._offset = np.asarray((delta_yx[1], delta_yx[0], 0.0), dtype=np.float32)
        self.shader_map()["offset"] = self._offset
        self.shader_imap()["offset"] = self._offset

    @arg_to_vec4
    def map(self, coords):
        result = np.asarray(coords, dtype=float).copy()
        result[..., :3] += self._offset * result[..., 3:4]
        return result

    @arg_to_vec4
    def imap(self, coords):
        result = np.asarray(coords, dtype=float).copy()
        result[..., :3] -= self._offset * result[..., 3:4]
        return result
