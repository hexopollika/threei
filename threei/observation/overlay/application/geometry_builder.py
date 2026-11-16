"""Independent scene builders using the shared observing geometry value."""
from dataclasses import dataclass, replace
from typing import Callable
from threei.observation.geometry import geometry_t
from threei.observation.overlay.application.build_contracts import _prepared_rebuild_context_t
from threei.observation.overlay.panel_state import block_t
from threei.observation.overlay.render_contracts import hud_layout_spec_t
from threei.observation.overlay.scene.geometry import geometry_scene
from threei.observation.overlay.scene.block_bounds import place_vertical_pair
from threei.observation.overlay.scene.geometry_info import geometry_info_scene
from threei.observation.overlay.scene_model import scene_t


def _layout(prepared: _prepared_rebuild_context_t, block: block_t, text_pct: int) -> hud_layout_spec_t:
    return hud_layout_spec_t(
        image_shape=prepared.image_shape,
        visible_bounds_yx=prepared.placement_bounds_yx,
        anchor=block.anchor,
        offset_yx=(float(block.offset_y_px), float(block.offset_x_px)),
        text_scale=prepared.render_settings.text_scale_pct * text_pct / 10000.0,
        data_per_screen_px_yx=prepared.data_per_screen_px_yx or (1.0, 1.0),
    )


@dataclass(frozen=True, slots=True)
class geometry_scenes_t:
    front: scene_t
    side: scene_t


def build_geometry_scenes(prepared: _prepared_rebuild_context_t, geometry: geometry_t | None,
                          measure_text: Callable[..., tuple[float, float]] | None = None) -> geometry_scenes_t:
    settings = prepared.render_settings
    block = settings.geometry_block
    scenes = []
    for side, visible, text_pct, weight in (
        (False, block.visible, settings.geometry_text_scale_pct, settings.geometry_weight_pct),
        (True, settings.ecliptic_block.visible, settings.ecliptic_text_scale_pct, settings.ecliptic_weight_pct),
    ):
        scene = geometry_scene(geometry, _layout(prepared, block, text_pct), block.scale_pct/100.0,
            measure_text, side, False, weight=weight/100.0) if visible else scene_t.empty()
        scene.text_items = [replace(item, text_scale=text_pct/100.0) for item in scene.text_items]
        scenes.append(scene)
    place_vertical_pair(tuple(scenes), _layout(prepared, block, 100))
    return geometry_scenes_t(*scenes)


def build_geometry_info_scene(prepared: _prepared_rebuild_context_t, geometry: geometry_t | None,
                              reason: str, measure_text: Callable[..., tuple[float, float]] | None = None) -> scene_t:
    block = prepared.render_settings.geometry_info_block
    if not block.visible:
        return scene_t.empty()
    scene = geometry_info_scene(geometry, _layout(prepared, block, block.scale_pct), reason, measure_text)
    scene.text_items = [replace(item, text_scale=block.scale_pct / 100.0) for item in scene.text_items]
    return scene
