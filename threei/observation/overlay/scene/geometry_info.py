"""Independent information block for the shared observing geometry."""
from __future__ import annotations

from typing import Callable
import numpy as np
from threei.observation.overlay.scene.block_bounds import place_scene
from threei.observation.overlay.visual.hud_text_metrics import observation_hud_text_metrics_t
from threei.observation.geometry import geometry_t
from threei.observation.overlay.render_contracts import hud_layout_spec_t
from threei.observation.overlay.scene.hud_geometry import hud_data_per_screen_px_yx
from threei.observation.overlay.scene_model import scene_t, text_item_t
from threei.observation.overlay.shapes import observation_component_ids_t

IDS = observation_component_ids_t()



def geometry_info_scene(geometry: geometry_t | None, layout: hud_layout_spec_t, reason: str = "",
                        measure_text: Callable[..., tuple[float, float]] | None = None) -> scene_t:
    scene = scene_t.empty()
    measure = measure_text or observation_hud_text_metrics_t().estimate_text_block_size_yx_px
    pixel = np.asarray(hud_data_per_screen_px_yx(layout))
    if geometry is None:
        lines = [reason or "Orbital geometry unavailable"]
    else:
        phase = float(np.degrees(np.arccos(np.clip(geometry.sun[2], -1, 1))))
        lines = [f"N up · E left | phase {phase:.1f}°", "Orbit ±12 h · dashed: far side"]
    top = 0.0
    for text in lines:
        scene.text_items.append(text_item_t((top*pixel[0], 0.0), text, "#bdd8e8"))
        height, _width = measure(text, text_scale=layout.text_scale)
        top += height + 2.0 * layout.text_scale
    scene.text_components[IDS.geometry_labels] = list(range(len(lines)))
    return place_scene(scene, layout, measure)
