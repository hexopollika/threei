# Copyright (c) 2026 Sattarov T.N.
# Licensed under the MIT License
from __future__ import annotations

import threei.observation.overlay.scene_model as scene_model
from threei.observation.overlay.shapes import observation_component_ids_t
from threei.ui.observation import block_hit_test, visual_updates
from dataclasses import dataclass, field, replace
import logging
from time import perf_counter
from typing import Any, Callable

import numpy as np

import threei.observation.overlay.render_contracts as render_contracts
from threei.observation.overlay.visual.vispy_text_policy import (
    DEFAULT_OBSERVATION_VISPY_TEXT_POLICY,
)

logger = logging.getLogger (__name__)
_RECTANGLE_FACES = np.asarray([[0, 1, 2], [0, 2, 3]], dtype=np.uint32)


@dataclass (slots = True)
class _preview_visual_record_t:
    source_layer: Any
    parent: Any
    line_nodes: list[Any]
    text_nodes: list[Any]
    visible_callback: Callable[[object], None] | None = None
    visible: bool = True
    warming: bool = False
    active_line_count: int = 0
    active_text_count: int = 0
    translation: Any = None
    translation_transform: Any = None
    source_transform: Any = None
    warmed: dict[int, tuple] = field(default_factory=dict)
    scene: scene_model.scene_t | None = None
    lines_by_index: dict[int, Any] = field(default_factory=dict)
    texts_by_index: dict[int, Any] = field(default_factory=dict)
    line_states: dict[int, visual_updates.line_state_t] = field(default_factory=dict)
    text_states: dict[int, visual_updates.text_state_t] = field(default_factory=dict)

    @property
    def active_nodes(self) -> tuple[Any, ...]:
        return tuple(self.line_nodes[:self.active_line_count]) + tuple(self.text_nodes[:self.active_text_count])

    @property
    def nodes (self) -> tuple[Any, ...]:
        return tuple (self.line_nodes) + tuple (self.text_nodes)


class observation_preview_visual_owner_t:
    """Internal vispy owner for transient observation drag-preview visuals."""

    def __init__ (
        self,
        *,
        viewer = None,
        font_family_resolver: Callable[[], str] | None = None,
    ):
        self._viewer = viewer
        self._font_family_resolver = font_family_resolver if callable (font_family_resolver) else None
        self._records_by_source_key: dict[str, _preview_visual_record_t] = {}
        self._highlighted: tuple[str, tuple[str, ...]] = ("", ())
        self._persistent_translation = False
        self._warned_unavailable = False
        self._text_policy = DEFAULT_OBSERVATION_VISPY_TEXT_POLICY

    def apply (
        self,
        *,
        spec: render_contracts.layer_apply_spec_t,
        scene: scene_model.scene_t,
    ) -> bool:
        return self._apply(spec, scene, True)

    def reserve(self, spec: render_contracts.layer_apply_spec_t, scene: scene_model.scene_t) -> bool:
        """Refresh the prepared full scene without rebuilding unchanged buffers."""
        self._persistent_translation = True
        return self._apply(spec, scene, False)

    def canvas_for_source(self, source_key: str):
        record = self._records_by_source_key.get(source_key)
        if record is None or record.scene is None or not record.scene.has_content() or not record.active_nodes:
            return None
        return getattr(record.active_nodes[0], "canvas", None)

    def is_preparing(self, source_key: str) -> bool:
        record = self._records_by_source_key.get(source_key)
        return record is not None and record.warming

    def activate(self, source_key: str, base_scene: scene_model.scene_t, components: tuple[str, ...]) -> bool:
        record = self._records_by_source_key.get(source_key)
        if record is None or record.scene is not base_scene:
            return False
        names = set(components)
        for nodes, mapping, indices, count_name in (
            (record.line_nodes, record.lines_by_index, self._component_indices(base_scene.components, names), "active_line_count"),
            (record.text_nodes, record.texts_by_index, self._component_indices(base_scene.text_components, names), "active_text_count"),
        ):
            selected = [mapping[i] for i in sorted(indices) if i in mapping]
            selected_ids = {id(node) for node in selected}
            nodes[:] = selected + [node for node in nodes if id(node) not in selected_ids]
            setattr(record, count_name, len(selected))
        record.visible = True
        self._sync_source_visibility(source_key)
        return bool(record.active_nodes)

    def warmup(self, source_key: str):
        """Prepare resources in batches of at most eight visuals, yielding once a batch reaches 50 ms."""
        record = self._records_by_source_key.get(source_key)
        if record is None or record.scene is None or not record.scene.has_content():
            return
        scene = record.scene
        pending = []
        for node in record.active_nodes:
            state = (record.line_states.get(id(node)), record.text_states.get(id(node)), id(node.transform))
            if record.warmed.get(id(node)) != state and getattr(node, "canvas", None) is not None:
                pending.append((node, state))
        if not pending:
            return
        record.warming = True
        for node, _ in pending:
            node.visible = False
        framebuffer = None
        try:
            yield  # Let the operation dialog and Qt process pending events first.
            from vispy import gloo
            framebuffer = gloo.FrameBuffer(color=gloo.RenderBuffer((1, 1)), depth=gloo.RenderBuffer((1, 1)))
            from threei.operation import checkpoint
            batch_started = perf_counter()
            batch_size = 0
            for index, (node, state) in enumerate(pending):
                checkpoint("Preparing display", index, len(pending), "visuals")
                if self._records_by_source_key.get(source_key) is not record or record.scene is not scene:
                    return
                canvas = node.canvas
                if canvas is None:
                    return
                # Offscreen work also runs while session restore suspends paints.
                # It requires a valid native context, not native paint delivery.
                native = canvas.native
                if not native.isValid():
                    return
                canvas.set_current()
                # Drain native-canvas work before binding the offscreen target.
                canvas.context.flush_commands()
                # SceneCanvas normally sets this guard while drawing. Offscreen
                # draws need it too: visibility changes must not enqueue a full
                # canvas repaint for every prepared line.
                was_drawing = getattr(canvas, "_drawing", False)
                canvas._drawing = True
                try:
                    with framebuffer:
                        try:
                            node.visible = True
                            node.draw()
                            canvas.context.flush_commands()
                        finally:
                            node.visible = False
                finally:
                    canvas._drawing = was_drawing
                # Restore the native framebuffer before yielding to Qt paint events.
                canvas.context.flush_commands()
                record.warmed[id(node)] = state
                batch_size += 1
                if batch_size >= 8 or perf_counter() - batch_started >= 0.05:
                    yield
                    batch_started = perf_counter()
                    batch_size = 0
        finally:
            if framebuffer is not None:
                framebuffer.delete()
            if self._records_by_source_key.get(source_key) is record and record.scene is scene:
                record.warming = False
                self._sync_source_visibility(source_key)


    def _apply(self, spec: render_contracts.layer_apply_spec_t, scene: scene_model.scene_t, visible: bool) -> bool:
        self.highlight_block("", ())
        source_key = self._source_key (spec)
        if not source_key:
            return False
        if not isinstance (scene, scene_model.scene_t) or not scene.has_content ():
            record = self._records_by_source_key.get(source_key)
            if record is not None:
                record.scene = scene
                record.warming = False
            self.hide_source (source_layer_key = source_key)
            return True
        source_layer = getattr (spec, "source_layer", None)
        parent, transform = self._visual_parent_and_transform (source_layer)
        if parent is None:
            self.hide_source (source_layer_key = source_key)
            self._warn_once ("Vispy observation overlay is unavailable for the current source layer.")
            return False
        try:
            record = self._record_for_apply (
                source_key,
                source_layer,
                parent,
            )
            record.visible = visible
            record.warming = False
            if self._persistent_translation:
                if record.translation_transform is None or record.source_transform is not transform:
                    from vispy.visuals.transforms import ChainTransform
                    from threei.ui.observation.preview_translation import translation_t
                    record.translation = translation_t()
                    record.translation_transform = ChainTransform([transform, record.translation])
                    record.source_transform = transform
                record.translation.set_delta((0.0, 0.0))
                transform = record.translation_transform
            else:
                record.translation = None
            self._update_nodes (
                record,
                parent,
                transform,
                self._preview_order (
                    parent,
                    source_layer,
                ),
                scene,
                float (getattr (spec, "text_base_size_px", 10.0)),
            )
        except Exception as exc:
            self.remove_source (source_layer_key = source_key)
            self._warn_once (f"Vispy observation overlay failed: {exc!r}")
            return False
        if not record.nodes:
            self.hide_source (source_layer_key = source_key)
            return False
        record.scene = scene
        retained_ids = {id(node) for node in record.nodes}
        record.warmed = {key: value for key, value in record.warmed.items() if key in retained_ids}
        self._sync_source_visibility (source_key)
        return True

    def pick_block(self, source_key: str, targets: tuple[block_hit_test.target_t, ...], position: tuple[float, float]) -> str:
        record = self._records_by_source_key.get(source_key)
        if record is None or record.scene is None or not record.visible or not getattr(record.source_layer, "visible", True):
            return ""
        return block_hit_test.pick(record.scene, record.lines_by_index, record.texts_by_index, targets, position)

    def highlight_block(self, source_key: str, components: tuple[str, ...]) -> None:
        selected = (source_key, components)
        if selected == self._highlighted:
            return
        for key, names, active in ((*self._highlighted, False), (source_key, components, True)):
            record = self._records_by_source_key.get(key)
            if record is None or record.scene is None:
                continue
            scene = record.scene
            for index in {i for name in names for i in scene.components.get(name, ())}:
                node = record.lines_by_index.get(index)
                if node is not None and not record.line_states[id(node)].filled:
                    node.set_data(width=self._line_width_px(scene.edge_widths[index]) + (1.5 if active else 0))
            for index in {i for name in names for i in scene.text_components.get(name, ())}:
                node = record.texts_by_index.get(index)
                if node is not None:
                    node.color = "white" if active else scene.text_items[index].text_color
        self._highlighted = selected

    def translate(self, source_layer_key: str, delta_yx: tuple[float, float]) -> bool:
        """Move prepared visuals without rebuilding vertices or text buffers."""
        record = self._records_by_source_key.get(source_layer_key)
        if record is None or not record.visible or not record.active_nodes:
            return False
        from vispy.visuals.transforms import ChainTransform
        from threei.ui.observation.preview_translation import translation_t

        if record.translation is None:
            translation = translation_t()
            # One chain for all nodes; source transforms remain live and untouched.
            transform = ChainTransform([record.active_nodes[0].transform, translation])
            for node in record.active_nodes:
                node.transform = transform
            record.translation = translation
        record.translation.set_delta(delta_yx)
        # Uniform changes do not invalidate the scene. One node update schedules
        # the shared canvas, including when the native window is obscured.
        record.active_nodes[0].update()
        return True

    @staticmethod
    def _component_indices(components: dict[str, list[int]], names: set[str]) -> set[int]:
        return {index for name in names for index in components.get(name, ())}

    def apply_components(self, spec: render_contracts.layer_apply_spec_t, scene: scene_model.scene_t) -> bool:
        """Commit coordinates of an unchanged-topology drag, preserving other buffers."""
        record = self._records_by_source_key.get(self._source_key(spec))
        if record is None or record.scene is None or record.scene is not spec.base_scene:
            return False
        names = set(spec.replace_components)
        line_indices = self._component_indices(scene.components, names)
        text_indices = self._component_indices(scene.text_components, names)
        if scene.components != record.scene.components or scene.text_components != record.scene.text_components:
            return False
        for index in line_indices:
            node = record.lines_by_index.get(index)
            if node is not None:
                if record.line_states[id(node)].filled:
                    node.set_data(vertices=self._shape_pos_xy(scene.shapes[index]), faces=_RECTANGLE_FACES)
                else:
                    node.set_data(pos=self._shape_pos_xy(scene.shapes[index]))
                record.line_states[id(node)] = replace(record.line_states[id(node)], points=tuple(tuple(p) for p in scene.shapes[index]))
        for index in text_indices:
            node = record.texts_by_index.get(index)
            if node is not None:
                node.pos = self._yx_to_xy(scene.text_items[index].anchor_yx)
                record.text_states[id(node)] = replace(record.text_states[id(node)], pos=self._yx_to_xy(scene.text_items[index].anchor_yx))
        record.scene = scene
        self._sync_source_visibility(self._source_key(spec))
        return True

    def hide_source (
        self,
        *,
        source_layer_key: str,
    ) -> None:
        key = str (source_layer_key or "")
        if not key:
            return
        record = self._records_by_source_key.get (key)
        if record is None:
            return
        record.visible = False
        self._sync_source_visibility (key)

    def remove_source (
        self,
        *,
        source_layer_key: str,
    ) -> None:
        key = str (source_layer_key or "")
        if not key:
            return
        if self._highlighted[0] == key:
            self.highlight_block("", ())
        record = self._records_by_source_key.pop (key, None)
        if record is None:
            return
        self._disconnect_source_visibility (record)
        for node in record.nodes:
            self._detach_node (node)

    def clear (self) -> None:
        for key in tuple (self._records_by_source_key):
            self.remove_source (source_layer_key = key)

    def dispose (self) -> None:
        self.clear ()

    def _record_for_apply (
        self,
        source_key: str,
        source_layer,
        parent,
    ) -> _preview_visual_record_t:
        key = str (source_key or "")
        record = self._records_by_source_key.get (key)
        if record is not None and record.parent is not parent:
            self.remove_source (source_layer_key = key)
            record = None
        if record is None:
            record = _preview_visual_record_t (
                source_layer,
                parent,
                line_nodes = [],
                text_nodes = [],
                visible_callback = self._connect_source_visibility (
                    key,
                    source_layer,
                ),
            )
            self._records_by_source_key [key] = record
        elif record.source_layer is not source_layer:
            self._disconnect_source_visibility (record)
            record.source_layer = source_layer
            record.visible_callback = self._connect_source_visibility (
                key,
                source_layer,
            )
        record.parent = parent
        return record

    def _update_nodes (
        self,
        record: _preview_visual_record_t,
        parent,
        transform,
        order: float,
        scene: scene_model.scene_t,
        text_base_size_px: float,
    ) -> None:
        shapes = list (getattr (scene, "shapes", []) or [])
        edge_colors = list (getattr (scene, "edge_colors", []) or [])
        edge_widths = list (getattr (scene, "edge_widths", []) or [])
        next_line_nodes: list[Any] = []
        old_scene = record.scene or scene_model.scene_t.empty()
        line_matches, spare_lines = visual_updates.reusable_nodes(old_scene.components, scene.components, record.lines_by_index, record.line_nodes)
        text_matches, spare_texts = visual_updates.reusable_nodes(old_scene.text_components, scene.text_components, record.texts_by_index, record.text_nodes)
        record.lines_by_index = {}
        ids = observation_component_ids_t()
        outline_indices = {i for component in (ids.geometry_outline, ids.ecliptic_outline, *ids.backgrounds)
                           for i in scene.components.get(component, ())}
        for idx, shape in enumerate (shapes):
            if len(shape) < 2:
                continue
            filled = scene.shape_types[idx] == "rectangle" and idx in outline_indices
            line = line_matches.get(idx)
            if line is not None and record.line_states.get(id(line)) is not None and record.line_states[id(line)].filled != filled:
                spare_lines.append(line)
                line = None
            if line is None:
                for candidate in spare_lines:
                    previous = record.line_states.get(id(candidate))
                    if previous is not None and previous.filled == filled:
                        line = candidate
                        spare_lines.remove(candidate)
                        break
            color = scene.face_colors[idx] if filled else self._value_at(edge_colors, idx, "yellow")
            width = float(self._value_at(edge_widths, idx, 1.0))
            line_state = visual_updates.line_state_t(tuple((float(p[0]), float(p[1])) for p in shape),
                visual_updates.color_key(color), width, filled)
            if filled:
                if line is None:
                    line = self._create_background_node(self._shape_pos_xy(shape), color)
                elif record.line_states.get(id(line)) != line_state:
                    line.set_data(vertices=self._shape_pos_xy(shape), faces=_RECTANGLE_FACES, color=color)
            elif line is None:
                line = self._create_line_node(self._shape_pos_xy(shape), color, width)
            elif record.line_states.get(id(line)) != line_state:
                self._update_line_node(line, self._shape_pos_xy(shape), color, width)
            self._prepare_node (
                line,
                parent,
                transform,
                float(order) - (0.001 if idx in outline_indices else 0.0),
            )
            record.line_states[id(line)] = line_state
            next_line_nodes.append (line)
            record.lines_by_index[idx] = line
        active_line_ids = {id(node) for node in next_line_nodes}
        stale_line_nodes = [node for node in record.line_nodes if id(node) not in active_line_ids]
        self._hide_stale_nodes (stale_line_nodes)
        record.line_nodes = next_line_nodes + list (stale_line_nodes)
        record.active_line_count = len (next_line_nodes)

        record.line_states = {id(node): record.line_states[id(node)] for node in record.line_nodes}
        font_family = self._font_family()
        next_text_nodes: list[Any] = []
        text_items = tuple (getattr (scene, "text_items", []) or ())
        record.texts_by_index = {}
        for item_index, item in enumerate(text_items):
            text = str (getattr (item, "text", "") or "")
            if not text.strip ():
                continue
            anchor_yx = tuple (getattr (item, "anchor_yx", (0.0, 0.0)))
            text_scale = self._finite_positive (getattr (item, "text_scale", 1.0), fallback = 1.0)
            anchor_y = self._text_anchor_y (getattr (item, "anchor_y", "top"))
            text_node = text_matches.get(item_index)
            if text_node is None and spare_texts:
                text_node = spare_texts.pop(0)
            if text_node is not None and record.text_states[id(text_node)].anchor_y != anchor_y:
                self._detach_node (text_node)
                text_node = None
            text_state = visual_updates.text_state_t(text, visual_updates.color_key(item.text_color), font_family,
                max(1.0, float(text_base_size_px)*text_scale), self._yx_to_xy(anchor_yx), anchor_y)
            if text_node is None:
                text_node = self._create_text_node (
                    text,
                    getattr (item, "text_color", "yellow"),
                    max (1.0, float (text_base_size_px) * float (text_scale)),
                    self._yx_to_xy (anchor_yx),
                    anchor_y,
                )
            elif record.text_states.get(id(text_node)) != text_state:
                self._update_text_node (
                    text_node,
                    text,
                    getattr (item, "text_color", "yellow"),
                    max (1.0, float (text_base_size_px) * float (text_scale)),
                    self._yx_to_xy (anchor_yx),
                )
            self._prepare_node (
                text_node,
                parent,
                transform,
                float (order) + 0.01,
            )
            record.text_states[id(text_node)] = text_state
            next_text_nodes.append (text_node)
            record.texts_by_index[item_index] = text_node
        active_text_ids = {id(node) for node in next_text_nodes}
        stale_text_nodes = [node for node in record.text_nodes if id(node) not in active_text_ids and getattr(node, "parent", None) is not None]
        self._hide_stale_nodes (stale_text_nodes)
        record.text_nodes = next_text_nodes + list (stale_text_nodes)
        record.text_states = {id(node): record.text_states[id(node)] for node in record.text_nodes}
        record.active_text_count = len (next_text_nodes)

    def _create_background_node(self, pos: np.ndarray, color):
        from vispy.scene.visuals import Mesh
        node = Mesh(vertices=pos, faces=_RECTANGLE_FACES, color=color)
        node.set_gl_state("translucent", depth_test=False)
        return node

    def _create_line_node (
        self,
        pos: np.ndarray,
        color,
        width: float,
    ):
        from vispy.scene.visuals import Line

        return Line (
            pos = pos,
            color = color,
            width = self._line_width_px (width),  # pyright: ignore[reportArgumentType] -- Vispy accepts fractional widths.
            connect = "strip",
            method = "agg",
            antialias = True,
        )

    def _update_line_node (
        self,
        line,
        pos: np.ndarray,
        color,
        width: float,
    ) -> None:
        changed = {}
        if not visual_updates.same_position(getattr(line, "pos", None), pos):
            changed["pos"] = pos
        if not visual_updates.same_color(getattr(line, "color", None), color):
            changed["color"] = color
        resolved_width = self._line_width_px(width)
        if getattr(line, "width", None) != resolved_width:
            changed["width"] = resolved_width
        if changed:
            line.set_data(**changed)


    def _create_text_node (
        self,
        text: str,
        color,
        font_size: float,
        pos: tuple[float, float],
        anchor_y: str,
    ):
        from vispy.scene.visuals import Text

        return Text (
            text = text,
            color = color,
            bold = True,
            face = self._font_family (),
            font_size = float (font_size),  # pyright: ignore[reportArgumentType] -- Vispy setter converts to float.
            pos = pos,
            anchor_x = "left",
            anchor_y = self._text_anchor_y (anchor_y),
            line_height = float (self._text_policy.line_height),
        )

    def _update_text_node (
        self,
        text_node,
        text: str,
        color,
        font_size: float,
        pos: tuple[float, float],
    ) -> None:
        rebuild_glyphs = getattr(text_node, "text", None) != text
        for name, value in (("bold", True), ("face", self._font_family()),
                            ("font_size", float(font_size)), ("line_height", float(self._text_policy.line_height))):
            if getattr(text_node, name, None) != value:
                setattr(text_node, name, value)
                rebuild_glyphs |= name != "font_size"
        if rebuild_glyphs:
            # Vispy's face/bold setters change the atlas but retain old glyph UVs.
            # Its public text setter invalidates vertices, positions and colours.
            text_node.text = text
        if not visual_updates.same_color(getattr(text_node, "color", None), color):
            text_node.color = color
        if not visual_updates.same_position(getattr(text_node, "pos", None), pos):
            text_node.pos = pos


    def _prepare_node (
        self,
        node,
        parent,
        transform,
        order: float,
    ) -> None:
        try:
            if getattr (node, "parent", None) is not parent:
                node.parent = parent
        except Exception:
            pass
        self._assign_order_if_changed (node, float (order))
        self._copy_transform (node, transform)

    def _preview_order (
        self,
        parent,
        source_layer,
    ) -> float:
        visual_order = self._visual_order (
            parent,
            source_layer,
        )
        if visual_order is not None:
            return float (visual_order) + 0.5
        layer_index_order = self._layer_index_order (
            source_layer,
        )
        if layer_index_order is not None:
            return float (layer_index_order) + 0.5
        return 0.5

    def _visual_parent_and_transform (self, source_layer) -> tuple[Any | None, Any | None]:
        if source_layer is None:
            return None, None
        visual_node = self._visual_node_for_layer (self._layer_to_visual (), source_layer)
        parent = getattr (visual_node, "parent", None)
        if parent is None:
            return None, None
        return parent, getattr (visual_node, "transform", None)

    def _layer_to_visual (self) -> dict:
        viewer = self._viewer
        for path in (
            ("window", "_qt_viewer", "canvas", "layer_to_visual"),
            ("window", "_qt_viewer", "layer_to_visual"),
        ):
            value = self._nested_attr (viewer, path)
            if isinstance (value, dict):
                return value
        return {}

    def _visual_order (
        self,
        parent,
        source_layer,
    ) -> float | None:
        layer_to_visual = self._layer_to_visual ()
        orders = []
        for layer in (source_layer,):
            visual_node = self._visual_node_for_layer (layer_to_visual, layer)
            if visual_node is None:
                continue
            if parent is not None and getattr (visual_node, "parent", None) is not parent:
                continue
            try:
                orders.append (float (getattr (visual_node, "order")))
            except Exception:
                continue
        if not orders:
            return None
        return max (orders)

    def _layer_index_order (
        self,
        source_layer,
    ) -> int | None:
        layers = getattr (self._viewer, "layers", None)
        if layers is None:
            return None
        indices = []
        for layer in (source_layer,):
            if layer is None:
                continue
            try:
                indices.append (int (layers.index (layer)))
            except Exception:
                continue
        if not indices:
            return None
        return max (indices)

    @staticmethod
    def _visual_node_for_layer (
        layer_to_visual: dict,
        layer,
    ):
        if layer is None or not isinstance (layer_to_visual, dict):
            return None
        try:
            vispy_layer = layer_to_visual.get (layer)
        except Exception:
            vispy_layer = None
        node = getattr (vispy_layer, "node", None)
        return node if node is not None else vispy_layer

    @staticmethod
    def _shape_pos_xy (shape) -> np.ndarray:
        points = []
        for point in list (shape or []):
            if not isinstance (point, (tuple, list)) or len (point) < 2:
                continue
            points.append (observation_preview_visual_owner_t._yx_to_xy (point))
        if not points:
            return np.zeros ((0, 2), dtype = np.float32)
        return np.asarray (points, dtype = np.float32).reshape ((len (points), 2))

    @staticmethod
    def _yx_to_xy (point) -> tuple[float, float]:
        return (float (point [1]), float (point [0]))

    @staticmethod
    def _assign_order_if_changed (node, order: float) -> None:
        try:
            current = float (getattr (node, "order"))
        except Exception:
            current = None
        if current is not None and np.isfinite (current) and abs (current - float (order)) <= 1.0e-9:
            return
        try:
            node.order = float (order)
        except Exception:
            pass

    @staticmethod
    def _copy_transform (node, transform) -> None:
        if transform is None:
            return
        try:
            if getattr (node, "transform", None) is transform:
                return
        except Exception:
            pass
        try:
            node.transform = transform
        except Exception:
            pass

    @staticmethod
    def _detach_node (node) -> None:
        try:
            node.parent = None
        except Exception:
            pass

    def _detach_stale_nodes (
        self,
        nodes,
    ) -> None:
        for node in tuple (nodes or ()):
            self._detach_node (node)

    def _hide_stale_nodes (
        self,
        nodes,
    ) -> None:
        for node in tuple (nodes or ()):
            self._set_node_visible (node, False)

    @staticmethod
    def _line_width_px (width: float) -> float:
        return max (0.25, float (width))

    def _connect_source_visibility (
        self,
        source_key: str,
        source_layer,
    ) -> Callable[[object], None] | None:
        events = getattr (source_layer, "events", None)
        visible_event = getattr (events, "visible", None)
        connect = getattr (visible_event, "connect", None)
        if not callable (connect):
            return None

        def _on_visible_changed (_event = None, *, key = str (source_key)) -> None:
            self._sync_source_visibility (key)

        try:
            connect (_on_visible_changed)
            return _on_visible_changed
        except Exception:
            return None

    def _disconnect_source_visibility (self, record: _preview_visual_record_t) -> None:
        callback = record.visible_callback
        if callback is None:
            return
        visible_event = getattr (getattr (record.source_layer, "events", None), "visible", None)
        disconnect = getattr (visible_event, "disconnect", None)
        if callable (disconnect):
            try:
                disconnect (callback)
            except Exception:
                pass

    def _sync_source_visibility (self, source_key: str) -> None:
        record = self._records_by_source_key.get (str (source_key or ""))
        if record is None:
            return
        visible = bool (record.visible) and not record.warming and bool (getattr (record.source_layer, "visible", True))
        for node in record.active_nodes:
            self._set_node_visible(node, visible)
        self._hide_stale_nodes (record.line_nodes [record.active_line_count:])
        self._hide_stale_nodes (record.text_nodes [record.active_text_count:])

    @staticmethod
    def _set_node_visible (node, visible: bool) -> None:
        try:
            if node.visible != bool(visible):
                node.visible = bool(visible)
        except Exception:
            pass

    def _font_family (self) -> str:
        resolver = self._font_family_resolver
        if callable (resolver):
            try:
                value = str (resolver () or "").strip ()
                if value:
                    return value
            except Exception:
                pass
        return "Arial"

    @staticmethod
    def _value_at (values: list[Any], idx: int, default):
        try:
            return values [int (idx)]
        except Exception:
            return default

    @staticmethod
    def _finite_positive (value, *, fallback: float) -> float:
        try:
            parsed = float (value)
        except Exception:
            parsed = float (fallback)
        if not np.isfinite (parsed) or parsed <= 0.0:
            return float (fallback)
        return float (parsed)

    @staticmethod
    def _text_anchor_y (value) -> str:
        text = str (value or "").strip ().lower ()
        if text in {"bottom", "top"}:
            return text
        return "top"

    @staticmethod
    def _nested_attr (
        obj,
        path: tuple[str, ...],
    ):
        current = obj
        for name in path:
            try:
                current = getattr (current, name)
            except Exception:
                return None
        return current

    @staticmethod
    def _source_key (spec: render_contracts.layer_apply_spec_t) -> str:
        return str (getattr (spec, "source_layer_key", "") or "")

    def _warn_once (self, message: str) -> None:
        if self._warned_unavailable:
            return
        self._warned_unavailable = True
        logger.warning ("%s", str (message))
