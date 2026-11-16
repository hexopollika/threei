"""Shared block envelope and placement in source data coordinates."""
from dataclasses import dataclass, replace
from typing import Callable
import numpy as np
from threei.observation.overlay.render_contracts import hud_layout_spec_t
from threei.observation.overlay.scene_model import scene_t
from threei.observation.overlay.scene.hud_geometry import hud_block_top_left_yx, hud_data_per_screen_px_yx


@dataclass(frozen=True, slots=True)
class bounds_t:
    low: tuple[float, float]
    high: tuple[float, float]

    @classmethod
    def from_points(cls, points, padding: float = 0.0) -> "bounds_t":
        values = np.asarray(points, dtype=float)
        return cls(tuple(values.min(axis=0)-padding), tuple(values.max(axis=0)+padding))

    @property
    def size(self) -> tuple[float, float]:
        return self.high[0]-self.low[0], self.high[1]-self.low[1]

    def contains(self, point) -> bool:
        return all(a <= p <= b for a, p, b in zip(self.low, point, self.high))


def place_scene(scene: scene_t, layout: hud_layout_spec_t, measure_text: Callable[..., tuple[float, float]], background_component: str | None = None, position: bool = True) -> scene_t:
    pixel = np.asarray(hud_data_per_screen_px_yx(layout))
    points = [np.asarray(shape)/pixel for shape in scene.shapes if len(shape)]
    for item in scene.text_items:
        height, width = measure_text(item.text, text_scale=layout.text_scale * item.text_scale)
        anchor = np.asarray(item.anchor_yx)/pixel
        # Vispy top-anchored glyphs extend toward negative canvas Y.
        if item.anchor_y == "top":
            anchor = anchor - (height, 0)
        points.append(np.asarray([anchor, anchor+(height, width)]))
    if not points:
        return scene
    bounds = bounds_t.from_points(np.concatenate(points), padding=10.0 if background_component else 4.0)
    if background_component:
        append_background(scene, bounds_t(tuple(np.asarray(bounds.low)*pixel), tuple(np.asarray(bounds.high)*pixel)), background_component)
    if not position:
        return scene
    height, width = bounds.size
    origin = np.asarray(hud_block_top_left_yx(layout, width, height))
    delta = origin - np.asarray(bounds.low)*pixel
    scene.shapes = [(np.asarray(shape)+delta).tolist() for shape in scene.shapes]
    scene.text_items = [replace(item, anchor_yx=tuple(np.asarray(item.anchor_yx)+delta)) for item in scene.text_items]
    return scene


def place_vertical_pair(scenes: tuple[scene_t, ...], layout: hud_layout_spec_t) -> None:
    """Align raw projected scenes along one X axis, with equal background widths."""
    active = [scene for scene in scenes if scene.shapes]
    if not active:
        return
    pixel = np.asarray(hud_data_per_screen_px_yx(layout))
    # Each geometry scene appends its padded background last.
    envelopes = [bounds_t.from_points(scene.shapes[-1]) for scene in active]
    left = min(bounds.low[1] for bounds in envelopes)
    right = max(bounds.high[1] for bounds in envelopes)
    gap = 20.0*pixel[0]
    height = sum(bounds.size[0] for bounds in envelopes) + gap*(len(active)-1)
    origin = np.asarray(hud_block_top_left_yx(layout, (right-left)/pixel[1], height/pixel[0]))
    top = 0.0
    for scene, bounds in zip(active, envelopes):
        y0, y1 = bounds.low[0], bounds.high[0]
        scene.shapes[-1] = [[y0, left], [y0, right], [y1, right], [y1, left]]
        delta = origin + np.array([top-y0, -left])
        scene.shapes = [(np.asarray(shape)+delta).tolist() for shape in scene.shapes]
        scene.text_items = [replace(item, anchor_yx=tuple(np.asarray(item.anchor_yx)+delta)) for item in scene.text_items]
        top += bounds.size[0]+gap


def append_background(scene: scene_t, bounds: bounds_t, component: str) -> None:
    y0, x0 = bounds.low
    y1, x1 = bounds.high
    index = len(scene.shapes)
    scene.shapes.append([[y0, x0], [y0, x1], [y1, x1], [y1, x0]])
    scene.shape_types.append("rectangle")
    scene.edge_colors.append("transparent")
    scene.edge_widths.append(0.0)
    scene.face_colors.append((0.0, 0.0, 0.0, 0.5))
    scene.texts.append("")
    scene.text_colors.append("transparent")
    scene.text_scales.append(1.0)
    scene.components[component] = [index]
