from __future__ import annotations

import threei.observation.overlay.scene_model as scene_model
from threei.observation.overlay.scene.palette import palette_t
from threei.observation.overlay.shapes import observation_component_ids_t, observation_style_t


class observation_scene_colorizer_t:
    def __init__(
        self,
        *,
        component_ids: observation_component_ids_t,
        default_style: observation_style_t,
    ) -> None:
        self._component_ids = component_ids
        self._default_style = default_style

    def apply(self, scene: scene_model.scene_t, palette: palette_t) -> scene_model.scene_t:
        component_colors = self._component_colors(palette)
        edge_colors = list(scene.edge_colors)
        text_colors = list(scene.text_colors)
        shape_count = len(scene.shapes)
        if len(edge_colors) < shape_count:
            edge_colors.extend([self._default_style.default_edge_color] * (shape_count - len(edge_colors)))
        if len(text_colors) < shape_count:
            text_colors.extend([self._default_style.text_color] * (shape_count - len(text_colors)))
        for component, color in component_colors.items():
            for index in scene.components.get(component, []):
                if 0 <= int(index) < shape_count:
                    edge_colors[int(index)] = color
                    text_colors[int(index)] = color

        colored_text_items = list(scene.text_items)
        for component, color in component_colors.items():
            for index in scene.text_components.get(component, []):
                resolved_index = int(index)
                if not 0 <= resolved_index < len(colored_text_items):
                    continue
                item = colored_text_items[resolved_index]
                colored_text_items[resolved_index] = scene_model.text_item_t(
                    anchor_yx=(float(item.anchor_yx[0]), float(item.anchor_yx[1])),
                    text=str(item.text),
                    text_color=color,
                    text_scale=float(item.text_scale),
                    anchor_y=str(item.anchor_y),
                )
        return scene_model.scene_t(
            shapes=list(scene.shapes),
            shape_types=list(scene.shape_types),
            edge_colors=edge_colors,
            edge_widths=list(scene.edge_widths),
            face_colors=list(scene.face_colors),
            texts=list(scene.texts),
            text_colors=text_colors,
            text_scales=list(scene.text_scales),
            components={name: list(indices) for name, indices in scene.components.items()},
            text_items=colored_text_items,
            text_components={name: list(indices) for name, indices in scene.text_components.items()},
        )

    def _component_colors(self, palette: palette_t) -> dict[str, str]:
        ids = self._component_ids
        return {
            ids.measurement_border: str(palette.measurement_area),
            ids.measurement_size_label: str(palette.measurement_labels),
            ids.compass_n: str(palette.compass_axes),
            ids.compass_e: str(palette.compass_axes),
            ids.compass_labels: str(palette.compass_axes),
            ids.direction_arrow: str(palette.sun_direction),
            ids.direction_label: str(palette.sun_direction),
            ids.ecliptic_coma: str(palette.geometry_coma),
            ids.ecliptic_orbit: str(palette.geometry_orbit),
            ids.ecliptic_sun: str(palette.geometry_sun),
            ids.geometry_coma: str(palette.geometry_coma),
            ids.geometry_orbit: str(palette.geometry_orbit),
            ids.geometry_sun: str(palette.geometry_sun),
            ids.geometry_labels: str(palette.geometry_text),
            ids.info_label: str(palette.info),
            ids.info_metrics_label: str(palette.info),
            ids.info_metrics_box: str(palette.info),
            ids.measurement_processing_label: str(palette.author),
        }
