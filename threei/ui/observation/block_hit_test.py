"""Canvas-space picking of rendered Observation blocks."""
from dataclasses import dataclass
from typing import Any
import numpy as np
from threei.observation.overlay.scene_model import scene_t
from threei.observation.overlay.scene.block_bounds import bounds_t


@dataclass(frozen=True, slots=True)
class target_t:
    key: str
    components: tuple[str, ...]
    border_only: bool = False


def _canvas_points(node: Any, points) -> np.ndarray:
    mapped = np.asarray(node.get_transform(map_from="visual", map_to="canvas").map(points))
    return mapped[..., :2] / mapped[..., 3:4]


def _text_box(node: Any) -> np.ndarray | None:
    # Vispy bounds() reports anchors, not glyph extents. Reuse the already drawn
    # glyph vertices; never generate glyphs or require a GL context on mouse move.
    vertices = getattr(node, "_vertices_data", None)
    if vertices is None or not len(vertices):
        return None
    local = np.asarray(vertices["a_position"], dtype=float)
    local = local * (float(node.font_size) * float(node.transforms.dpi) / 72.0)
    local[:, 1] *= -1
    anchor = _canvas_points(node, node.pos)[0]
    return np.asarray([anchor + local.min(axis=0), anchor + local.max(axis=0)])


def pick(scene: scene_t, lines: dict[int, Any], texts: dict[int, Any],
         targets: tuple[target_t, ...], position: tuple[float, float]) -> str:
    point = np.asarray(position, dtype=float)
    if point.shape != (2,) or not np.isfinite(point).all():
        return ""
    candidates = []
    for priority, target in enumerate(targets):
        bounds = []
        element_hit = False
        line_indices = {i for c in target.components for i in scene.components.get(c, ())}
        for index in line_indices:
            node = lines.get(index)
            if node is None or not node.visible:
                continue
            path = _canvas_points(node, np.asarray(scene.shapes[index])[:, ::-1])
            if not len(path):
                continue
            bounds.extend((path.min(axis=0), path.max(axis=0)))
            if (not target.border_only and index < len(scene.shape_types)
                    and scene.shape_types[index] == "rectangle" and len(path) == 4
                    and index < len(scene.face_colors) and np.asarray(scene.face_colors[index]).shape == (4,)
                    and float(scene.face_colors[index][3]) > 0):
                # Convex quad in canvas coordinates; supports rotated source transforms.
                edges = np.roll(path, -1, axis=0) - path
                delta = point - path
                cross = edges[:, 0]*delta[:, 1] - edges[:, 1]*delta[:, 0]
                element_hit |= bool(np.all(cross >= -1e-8) or np.all(cross <= 1e-8))
            if len(path) > 1:
                starts, vectors = path[:-1], np.diff(path, axis=0)
                lengths = np.sum(vectors*vectors, axis=1)
                fraction = np.clip(np.sum((point-starts)*vectors, axis=1) / np.maximum(lengths, 1e-12), 0, 1)
                distance = np.linalg.norm(point-starts-fraction[:, None]*vectors, axis=1)
                element_hit |= bool(np.any(distance <= max(5.0, float(scene.edge_widths[index])/2 + 3)))
        text_indices = {i for c in target.components for i in scene.text_components.get(c, ())}
        for index in text_indices:
            node = texts.get(index)
            if node is not None and node.visible:
                box = _text_box(node)
                if box is not None:
                    bounds.extend(box)
                    element_hit |= bounds_t.from_points(box, padding=4.0).contains(point)
        if not bounds:
            continue
        envelope = bounds_t.from_points(bounds, padding=4.0)
        if element_hit:
            # Text/small blocks take priority over larger diagrams; stable order
            # resolves identical bounds. The measurement border is always last.
            candidates.append((target.border_only, float(np.prod(envelope.size)), priority, target.key))
    return min(candidates)[-1] if candidates else ""
