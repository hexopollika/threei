"""Decorate final block scenes without changing content positions or layout."""
from __future__ import annotations

from typing import TYPE_CHECKING
import numpy as np

from threei.observation.overlay.render_contracts import settings_t
from threei.observation.overlay.scene.block_bounds import append_background, bounds_t
from threei.observation.overlay.scene_model import scene_t
from threei.observation.overlay.shapes import observation_component_ids_t

if TYPE_CHECKING:
    from threei.observation.overlay.scene_manager import observation_scene_manager_t


def decorate(scene: scene_t, settings: settings_t, pixel_yx: tuple[float, float],
             manager: observation_scene_manager_t) -> scene_t:
    ids = observation_component_ids_t()
    # Geometry has already used its padded rectangles for linked placement.
    # Removing only their visuals keeps projection coordinates unchanged.
    hidden = {name for name, enabled in (
        (ids.geometry_background, settings.geometry_block.background),
        (ids.ecliptic_background, settings.ecliptic_block.background),
    ) if not enabled}
    result = manager.keep_components(scene, tuple(
        name for name in dict.fromkeys((*scene.components, *scene.text_components)) if name not in hidden
    ))
    groups = (
        (ids.measurement_area_background, settings.measurement_area_background, (ids.measurement_border,)),
        (ids.measurement_text_background, settings.measurement_text_block.background, (ids.measurement_size_label,)),
        (ids.compass_background, settings.compass_block.background, ids.compass_components),
        (ids.info_background, settings.info_block.background, ids.info_components),
        (ids.author_background, settings.author_block.background, ids.author_components),
        (ids.geometry_info_background, settings.geometry_info_block.background, ids.geometry_info_components),
    )
    pixel = np.asarray(pixel_yx)
    for component, enabled, members in groups:
        if not enabled:
            continue
        shape_indices = {i for name in members if name not in (*ids.backgrounds, ids.layout_border)
                         for i in result.components.get(name, ())}
        text_indices = {i for name in members for i in result.text_components.get(name, ())}
        points = [np.asarray(result.shapes[i])/pixel for i in shape_indices if result.shapes[i]]
        for i in text_indices:
            item = result.text_items[i]
            text_bounds = manager.background_text_bounds(item, settings.text_scale_pct/100.0)
            anchor = np.asarray(item.anchor_yx)/pixel
            points.append(anchor + np.asarray([text_bounds.low, text_bounds.high]))
        if not points:
            continue
        padding = 0.0 if component == ids.measurement_area_background else 10.0
        bounds = bounds_t.from_points(np.concatenate(points), padding)
        data_bounds = bounds_t(tuple(np.asarray(bounds.low)*pixel), tuple(np.asarray(bounds.high)*pixel))
        append_background(result, data_bounds, component)
    return result
