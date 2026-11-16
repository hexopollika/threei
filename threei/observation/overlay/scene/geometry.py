"""Orthographic telescope view of a schematic ellipsoidal coma and actual orbital arc."""
from __future__ import annotations

from typing import Callable
from dataclasses import replace
import numpy as np
from threei.observation.overlay.scene.block_bounds import place_scene
from threei.observation.overlay.scene.palette import DEFAULT
from threei.observation.overlay.visual.hud_text_metrics import observation_hud_text_metrics_t
from threei.observation.geometry import geometry_t, side_geometry
from threei.observation.overlay.render_contracts import hud_layout_spec_t
from threei.observation.overlay.scene.hud_geometry import hud_data_per_screen_px_yx
from threei.observation.overlay.scene_model import scene_t, text_item_t
from threei.observation.overlay.shapes import observation_component_ids_t

IDS = observation_component_ids_t()
ECLIPTIC_IDS = replace(IDS, geometry_background=IDS.ecliptic_background, geometry_outline=IDS.ecliptic_outline, geometry_coma=IDS.ecliptic_coma,
                      geometry_orbit=IDS.ecliptic_orbit, geometry_sun=IDS.ecliptic_sun)


class _drawing_t:
    def __init__(self, layout: hud_layout_spec_t, scale: float, weight: float, ids: observation_component_ids_t):
        self.ids = ids
        self.depth_direction = np.array([0., 0., 1.])
        self.scene = scene_t.empty()
        self.scale = scale
        self.weight = weight
        self.pixel = np.asarray(hud_data_per_screen_px_yx(layout))
        self.step = self.pixel * scale
        self.origin = np.zeros(2)
        self.diagram_origin = self.origin
        # The builder applies local text scale; render settings apply global scale.
        self.text_scale = 1.0

    def line(self, xy, component: str, color: str, width: float = 1.8):
        yx = (np.asarray(xy, dtype=float)[:, ::-1] + 40) * self.step + self.diagram_origin
        index = len(self.scene.shapes)
        self.scene.shapes.append(yx.tolist())
        self.scene.shape_types.append("path")
        self.scene.edge_colors.append(color)
        self.scene.edge_widths.append(width * self.weight)
        self.scene.face_colors.append((0, 0, 0, 0))
        self.scene.texts.append("")
        self.scene.text_colors.append(color)
        self.scene.text_scales.append(self.text_scale)
        self.scene.components.setdefault(component, []).append(index)

    def near(self, vectors):
        # Identical telescope-relative depth convention in both projections.
        return np.asarray(vectors) @ self.depth_direction >= -1e-12

    def label(self, xy, text: str, color: str, component: str | None = None):
        yx = (np.asarray(xy)[::-1] + 40) * self.step + self.diagram_origin
        index = len(self.scene.text_items)
        self.scene.text_items.append(text_item_t(tuple(yx), text, color, self.text_scale))
        self.scene.text_components.setdefault(component or self.ids.geometry_sun, []).append(index)

    def curve(self, points, near, component: str, color: str):
        # Dashes are geometry, so both final rendering and drag preview agree.
        xy = 120 - np.asarray(points)[:, :2] * 105
        run = []
        for i in range(len(xy) - 1):
            visible = bool(near[i]) or (i % 8 < 4)
            if visible:
                if not run:
                    run.append(xy[i])
                run.append(xy[i + 1])
            elif run:
                self.line(run, component, color)
                run = []
        if run:
            self.line(run, component, color)

    def arrow(self, vector, component: str, color: str):
        vector = np.asarray(vector)
        tip = 120 - vector[:2] * 105
        if np.linalg.norm(vector[:2]) < 0.015:
            # Looking along the ray: dot = toward us, cross = away from us.
            t = np.linspace(0, 2 * np.pi, 33)
            self.line(np.column_stack([120 + 5*np.cos(t), 120 + 5*np.sin(t)]), component, color)
            if vector[2] >= 0:
                self.line([[119, 120], [121, 120]], component, color, 3)
            else:
                self.line([[117, 117], [123, 123]], component, color)
                self.line([[117, 123], [123, 117]], component, color)
            return tip
        points = np.linspace(np.zeros(3), vector, 41)
        self.curve(points, self.near(points), component, color)
        back = (np.array([120, 120]) - tip)
        back /= np.linalg.norm(back)
        wing = np.array([-back[1], back[0]])
        self.line([tip + 7*back + 3*wing, tip, tip + 7*back - 3*wing], component, color)
        return tip


def geometry_scene(geometry: geometry_t | None, layout: hud_layout_spec_t, scale: float, measure_text: Callable[..., tuple[float, float]] | None = None, side: bool = False, position: bool = True, *, weight: float = 1.0) -> scene_t:
    ids = ECLIPTIC_IDS if side else IDS
    drawing = _drawing_t(layout, scale, weight, ids)
    measure = measure_text or observation_hud_text_metrics_t().estimate_text_block_size_yx_px
    view = side_geometry(geometry) if side and geometry is not None else None
    if side:
        if view is None:
            message = "Geometry side: ephemeris unavailable"
            drawing.label((0, 0), message, "#ffffff", IDS.ecliptic_labels)
            return place_scene(drawing.scene, layout, measure, ids.geometry_background, position)
        geometry = view.geometry
        drawing.depth_direction = np.asarray(view.telescope)
    if geometry is None:
        return drawing.scene
    u = np.asarray(geometry.tangent)
    w = np.asarray(geometry.normal)
    v = np.cross(w, u)
    t = np.linspace(0, 2*np.pi, 97)
    a, b = 0.43, 0.24
    # Ellipsoid meridians, with back-facing portions dashed.
    for angle in np.linspace(0, np.pi, 4, endpoint=False):
        radial = v*np.cos(angle) + w*np.sin(angle)
        points = a*np.cos(t)[:, None]*u + b*np.sin(t)[:, None]*radial
        normals = np.cos(t)[:, None]*u/a + np.sin(t)[:, None]*radial/b
        drawing.curve(points, drawing.near(normals), ids.geometry_coma, DEFAULT.geometry_coma)
    for latitude in (-0.55, 0, 0.55):
        ring = np.sqrt(1-latitude**2)*(np.cos(t)[:, None]*v + np.sin(t)[:, None]*w)
        points = a*latitude*u + b*ring
        normals = latitude*u/a + ring/b
        drawing.curve(points, drawing.near(normals), ids.geometry_coma, DEFAULT.geometry_coma)
    trajectory = np.asarray(geometry.trajectory)
    extent = float(np.max(np.linalg.norm(trajectory, axis=1)))
    if extent > 0:
        trajectory = trajectory / extent * 1.45
        # Interpolate only for uniform dash spacing; positions come from Horizons.
        dense = np.vstack([np.linspace(p, q, 7, endpoint=False) for p, q in zip(trajectory[:-1], trajectory[1:])]
                          + [trajectory[-1:]])
        drawing.curve(dense, drawing.near(dense), ids.geometry_orbit, DEFAULT.geometry_orbit)
        tip = 120 - trajectory[-1, :2]*105
        back = (trajectory[-2, :2] - trajectory[-1, :2]) * -105
        length = float(np.linalg.norm(back))
        if length > 1e-8:
            back /= length
            wing = np.array([-back[1], back[0]])
            drawing.line([tip+7*back+3*wing, tip, tip+7*back-3*wing], ids.geometry_orbit, DEFAULT.geometry_orbit)
    if view is not None:
        tip = drawing.arrow(np.asarray(view.telescope)*0.92, IDS.ecliptic_telescope, "#ffffff")
        label = "Telescope"
        drawing.label(tuple(tip + [6, 10]), label, "#ffffff", IDS.ecliptic_telescope)
        drawing.label((0, -30), "Side view", "#ffffff", IDS.ecliptic_labels)
    tip = drawing.arrow(np.asarray(geometry.sun)*0.78, ids.geometry_sun, DEFAULT.geometry_sun)
    drawing.label(tuple(tip + [6, -12]), "Sun", DEFAULT.geometry_sun)
    measure = measure_text or observation_hud_text_metrics_t().estimate_text_block_size_yx_px
    return place_scene(drawing.scene, layout, measure, ids.geometry_background, position)
