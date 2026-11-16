# Copyright (c) 2026 Sattarov T.N.
# Licensed under the MIT License
from __future__ import annotations

import threei.observation.overlay.scene_model as scene_model
from threei.ui.observation import block_hit_test
from dataclasses import dataclass, replace
from time import perf_counter
from typing import TYPE_CHECKING, Iterator, Protocol, cast

if TYPE_CHECKING:
    from vispy.scene import SceneCanvas

import threei.observation.overlay.preview_contracts as preview_contracts
import threei.observation.overlay.render_contracts as render_contracts
from threei.ui.observation.preview_visual_owner import observation_preview_visual_owner_t
from threei.ui.observation.runtime_store import observation_runtime_store_t
from threei.ui.observation.scene_visual_owner import observation_scene_visual_owner_t


class _preview_visual_owner_protocol_t (Protocol):
    def translate(self, source_layer_key: str, delta_yx: tuple[float, float]) -> bool:
        ...

    def apply (
        self,
        *,
        spec: render_contracts.layer_apply_spec_t,
        scene: scene_model.scene_t,
    ) -> bool:
        ...

    def hide_source (
        self,
        *,
        source_layer_key: str,
    ) -> None:
        ...

    def remove_source (
        self,
        *,
        source_layer_key: str,
    ) -> None:
        ...

    def dispose (self) -> None:
        ...


class _scene_visual_owner_protocol_t (Protocol):
    def apply_components(self, spec: render_contracts.layer_apply_spec_t, scene: scene_model.scene_t) -> bool:
        ...

    def apply (
        self,
        *,
        spec: render_contracts.layer_apply_spec_t,
        scene: scene_model.scene_t,
    ) -> bool:
        ...

    def remove_source (
        self,
        *,
        source_layer_key: str,
    ) -> None:
        ...

    def dispose (self) -> None:
        ...


@dataclass (slots = True, frozen = True)
class observation_display_apply_result_t:
    scene: scene_model.scene_t
    timings_ms: tuple [tuple [str, float], ...] = ()
    applied_immediately: bool = False


@dataclass (slots = True, frozen = True)
class _observation_preview_session_t:
    request: preview_contracts.request_t
    visual_active: bool = False
    last_delta_yx: tuple [float, float] = (0.0, 0.0)


class observation_display_owner_t:
    """Lifecycle boundary for materializing observation overlay scenes in napari."""

    def __init__ (
        self,
        *,
        overlay_scene_manager,
        viewer = None,
        runtime_store: observation_runtime_store_t | None = None,
        preview_visual_owner: _preview_visual_owner_protocol_t | None = None,
        scene_visual_owner: _scene_visual_owner_protocol_t | None = None,
    ):
        self._overlay_scene_manager = overlay_scene_manager
        self._viewer = viewer
        self._runtime_store = (
            runtime_store
            if isinstance(runtime_store, observation_runtime_store_t)
            else observation_runtime_store_t()
        )
        self._preview_visual_owner: _preview_visual_owner_protocol_t = (
            cast (_preview_visual_owner_protocol_t, preview_visual_owner)
            if self._is_preview_visual_owner (preview_visual_owner)
            else observation_preview_visual_owner_t (viewer = viewer)
        )
        self._scene_visual_owner: _scene_visual_owner_protocol_t = (
            cast (_scene_visual_owner_protocol_t, scene_visual_owner)
            if self._is_scene_visual_owner (scene_visual_owner)
            else observation_scene_visual_owner_t (viewer = viewer)
        )
        self._preview_session: _observation_preview_session_t | None = None
        self._deferred_preparation: set[str] = set()
        self._preparation_canvas: SceneCanvas | None = None

    def pick_block(self, source_key: str, targets: tuple[block_hit_test.target_t, ...], position: tuple[float, float]) -> str:
        if self._rendering_pending(source_key):
            return ""
        pick = getattr(self._scene_visual_owner, "pick_block", None)
        return str(pick(source_key, targets, position)) if callable(pick) else ""

    def highlight_block(self, source_key: str, components: tuple[str, ...]) -> None:
        highlight = getattr(self._scene_visual_owner, "highlight_block", None)
        if callable(highlight):
            highlight(source_key, components)

    def merge_and_apply (
        self,
        *,
        layer_specs: tuple [render_contracts.layer_apply_spec_t, ...],
    ) -> observation_display_apply_result_t:
        resolved_specs = tuple (
            spec
            for spec in tuple (layer_specs)
            if isinstance (spec, render_contracts.layer_apply_spec_t)
        )
        if len (resolved_specs) <= 0:
            return observation_display_apply_result_t (
                scene_model.scene_t.empty (),
            )

        timings_ms: list [tuple [str, float]] = []
        merged_scene = scene_model.scene_t.empty ()
        applied_immediately = False
        for idx, spec in enumerate (resolved_specs):
            layer_scene = self._merge_single_layer (
                spec,
                idx,
                timings_ms,
            )
            if idx <= 0:
                merged_scene = layer_scene
            else:
                merged_scene = self._overlay_scene_manager.combine_components (
                    merged_scene,
                    layer_scene,
                )
            action = self._materialize_layer (
                spec,
                layer_scene,
                idx,
                timings_ms,
            )
            applied_immediately = bool (applied_immediately or action == "applied")

        return observation_display_apply_result_t (
            merged_scene,
            tuple (timings_ms),
            applied_immediately,
        )

    def apply_preview (
        self,
        request: preview_contracts.request_t,
    ) -> preview_contracts.result_t:
        if not isinstance (request, preview_contracts.request_t):
            return preview_contracts.result_t.empty (
                reason = "invalid_request",
            )
        current = self._runtime_store.current_scene(request.source_layer_key)
        if current is not None and current is not request.base_scene:
            return preview_contracts.result_t.empty(reason="source_scene_changed")
        spec = render_contracts.layer_apply_spec_t(
            request.base_scene, replace_components=request.replace_components,
            added_scene=request.component_scene, layout_side_px=request.layout_side_px,
            text_base_size_px=request.text_base_size_px,
            source_layer_key=request.source_layer_key, source_layer=request.source_layer,
        )
        if current is request.base_scene:
            merged_scene = self._moved_components(request)
        else:
            translated = self._overlay_scene_manager.translate_scene(request.component_scene, request.delta_yx)
            spec = replace(spec, added_scene=translated)
            merged_scene = self._merge_single_layer(spec, 0, [])
        timings_ms: list [tuple [str, float]] = []
        applied = self._apply_preview_scene (
            spec,
            merged_scene,
            str (request.source_layer_key or ""),
            timings_ms,
        )
        return preview_contracts.result_t (
            merged_scene,
            timings_ms = tuple (timings_ms),
            applied = bool (applied),
            fallback_used = False,
            reason = "applied" if bool (applied) else "not_applied",
        )

    @staticmethod
    def _moved_components(request: preview_contracts.request_t) -> scene_model.scene_t:
        base = request.base_scene
        moved = replace(base, shapes=list(base.shapes), text_items=list(base.text_items))
        dy, dx = request.delta_yx
        lines = {index for name in request.replace_components for index in base.components.get(name, ())}
        texts = {index for name in request.replace_components for index in base.text_components.get(name, ())}
        for index in lines:
            moved.shapes[index] = [[float(y) + dy, float(x) + dx] for y, x in base.shapes[index]]
        for index in texts:
            item = base.text_items[index]
            moved.text_items[index] = replace(item, anchor_yx=(item.anchor_yx[0] + dy, item.anchor_yx[1] + dx))
        return moved

    def begin_preview (
        self,
        request: preview_contracts.request_t,
    ) -> preview_contracts.result_t:
        if not isinstance (request, preview_contracts.request_t):
            self._preview_session = None
            return preview_contracts.result_t.empty (
                reason = "invalid_request",
            )
        if self._rendering_pending(request.source_layer_key):
            return preview_contracts.result_t.empty(reason="preparing_display")
        self.end_preview(commit=False)
        normalized_request = self._preview_request_with_delta (
            request,
            request.delta_yx,
        )
        normalized_delta_yx = self._preview_delta_tuple (normalized_request.delta_yx)
        translated_scene = self._overlay_scene_manager.translate_scene (
            normalized_request.component_scene,
            normalized_request.delta_yx,
        )
        activate = getattr(self._preview_visual_owner, "activate", None)
        prepared = callable(activate) and normalized_delta_yx == (0.0, 0.0) and activate(
            normalized_request.source_layer_key, normalized_request.base_scene, normalized_request.replace_components,
        )
        visual_applied = bool(prepared) or bool(self._apply_preview_visual(normalized_request, translated_scene))
        if visual_applied:
            visual_applied = self._preview_visual_owner.translate(normalized_request.source_layer_key, (0.0, 0.0))
        self._preview_session = _observation_preview_session_t (
            normalized_request,
            visual_active = bool (visual_applied),
            last_delta_yx = normalized_delta_yx,
        )
        if not visual_applied:
            self.end_preview(commit=False)
            return preview_contracts.result_t (
                scene = scene_model.scene_t.empty (),
                applied = False,
                fallback_used = False,
                reason = "visual_unavailable_not_applied",
            )
        return preview_contracts.result_t (
            translated_scene,
            applied = True,
            fallback_used = False,
            reason = "visual_preview",
        )

    def update_preview (
        self,
        delta_yx: tuple [float, float],
    ) -> preview_contracts.result_t:
        session = self._preview_session
        if session is None:
            return preview_contracts.result_t.empty (
                reason = "no_session",
            )
        current = self._runtime_store.current_scene(session.request.source_layer_key)
        if current is not None and current is not session.request.base_scene:
            self.end_preview(commit=False)
            return preview_contracts.result_t.empty(reason="source_scene_changed")
        normalized_delta_yx = self._preview_delta_tuple(delta_yx)
        if normalized_delta_yx == session.last_delta_yx and session.visual_active:
            return preview_contracts.result_t(scene_model.scene_t.empty(), applied=True, reason="unchanged")
        initial_delta = session.request.delta_yx
        relative_delta = (normalized_delta_yx[0] - initial_delta[0], normalized_delta_yx[1] - initial_delta[1])
        applied = bool(session.visual_active) and self._preview_visual_owner.translate(
            session.request.source_layer_key, relative_delta,
        )
        self._preview_session = _observation_preview_session_t(
            session.request, visual_active=applied, last_delta_yx=normalized_delta_yx,
        )
        if not applied:
            self.end_preview(commit=False)
        # No scene materialization during movement. Callers consume applied/timings;
        # apply_preview still materializes and commits the final scene on release.
        return preview_contracts.result_t(
            scene_model.scene_t.empty(), applied=applied,
            reason="visual_preview" if applied else "visual_update_not_applied",
        )

    def end_preview (
        self,
        *,
        commit: bool = True,
    ) -> preview_contracts.result_t:
        session = self._preview_session
        self._preview_session = None
        if session is None:
            return preview_contracts.result_t.empty (
                reason = "no_session",
            )
        if bool (commit):
            self._hide_preview_visual (session.request)
            return preview_contracts.result_t.empty (
                reason = "committed",
            )
        self._hide_preview_visual (session.request)
        return preview_contracts.result_t (
            session.request.base_scene,
            applied = True,
            fallback_used = False,
            reason = "hidden",
        )

    @staticmethod
    def _preview_request_with_delta (
        request: preview_contracts.request_t,
        delta_yx: tuple [float, float],
    ) -> preview_contracts.request_t:
        return replace (
            request,
            delta_yx = (float (delta_yx [0]), float (delta_yx [1])),
        )

    @staticmethod
    def _preview_delta_tuple (
        delta_yx: tuple [float, float],
    ) -> tuple [float, float]:
        return (float (delta_yx [0]), float (delta_yx [1]))

    def _apply_preview_materialized_scene (
        self,
        request: preview_contracts.request_t,
        scene: scene_model.scene_t,
        timing_prefix: str,
    ) -> preview_contracts.result_t:
        spec = self._preview_spec_for_scene (
            request,
            scene,
        )
        timings_ms: list [tuple [str, float]] = []
        applied = self._apply_preview_scene (
            spec,
            scene,
            str (request.source_layer_key or ""),
            timings_ms,
        )
        renamed_timings = tuple (
            (
                str (name).replace ("preview", str (timing_prefix or "preview"), 1),
                float (elapsed),
            )
            for name, elapsed in timings_ms
        )
        return preview_contracts.result_t (
            scene,
            renamed_timings,
            applied = bool (applied),
            reason = "applied" if bool (applied) else "not_applied",
        )

    def _apply_preview_visual (
        self,
        request: preview_contracts.request_t,
        scene: scene_model.scene_t,
    ) -> bool:
        return bool (self._preview_visual_owner.apply (
            spec = self._preview_spec_for_scene (
                request,
                scene,
            ),
            scene = scene,
        ))

    def _hide_preview_visual (
        self,
        request: preview_contracts.request_t,
    ) -> None:
        hide_source = getattr (self._preview_visual_owner, "hide_source", None)
        if callable (hide_source):
            hide_source (
                source_layer_key = str (request.source_layer_key or ""),
            )
            return
        self._remove_preview_visual (request)

    def _remove_preview_visual (
        self,
        request: preview_contracts.request_t,
    ) -> None:
        self._preview_visual_owner.remove_source (
            source_layer_key = str (request.source_layer_key or ""),
        )

    def _preview_spec_for_scene (
        self,
        request: preview_contracts.request_t,
        scene: scene_model.scene_t,
    ) -> render_contracts.layer_apply_spec_t:
        return render_contracts.layer_apply_spec_t (
            base_scene = scene_model.scene_t.empty (),
            replace_components = tuple (),
            added_scene = scene,
            layout_side_px = float (request.layout_side_px),
            text_base_size_px = float (request.text_base_size_px),
            source_layer_key = str (request.source_layer_key or ""),
            source_layer = request.source_layer,
        )

    def _merge_single_layer (
        self,
        layer_spec: render_contracts.layer_apply_spec_t,
        layer_index: int,
        timings_ms: list [tuple [str, float]],
    ) -> scene_model.scene_t:
        added_scene = (
            layer_spec.added_scene
            if isinstance (layer_spec.added_scene, scene_model.scene_t)
            else scene_model.scene_t.empty ()
        )
        merge_started_at = perf_counter ()
        base_scene = self._base_scene_for_spec (layer_spec)
        merged_scene = self._overlay_scene_manager.merge_components_preserving_others (
            base_scene,
            layer_spec.replace_components,
            added_scene,
        )
        timings_ms.append ((
            f"merge_apply.layer{int (layer_index)}.merge",
            self._elapsed_ms (merge_started_at),
        ))
        return merged_scene

    def _materialize_layer (
        self,
        spec: render_contracts.layer_apply_spec_t,
        merged_scene: scene_model.scene_t,
        layer_index: int,
        timings_ms: list [tuple [str, float]],
    ) -> str:
        source_layer_key = self._source_layer_key(spec)
        if not source_layer_key:
            return "skipped"
        apply_started_at = perf_counter ()
        self._apply_pending_scene (
            spec,
            merged_scene,
            source_layer_key,
            layer_index,
            timings_ms,
        )
        timings_ms.append ((
            f"merge_apply.layer{int (layer_index)}.apply_immediate",
            self._elapsed_ms (apply_started_at),
        ))
        return "applied"

    def _apply_pending_scene (
        self,
        spec: render_contracts.layer_apply_spec_t,
        scene: scene_model.scene_t,
        source_layer_key: str,
        layer_index: int,
        timings_ms: list [tuple [str, float]] | None,
    ) -> None:
        if not isinstance(scene, scene_model.scene_t):
            return
        session = self._preview_session
        if session is not None and session.request.source_layer_key == source_layer_key:
            self.end_preview(commit=False)
        apply_started_at = perf_counter ()
        self._scene_visual_owner.apply (
            spec = spec,
            scene = scene,
        )
        reserve = getattr(self._preview_visual_owner, "reserve", None)
        if callable(reserve):
            reserve(spec, scene)
        self._prepare_rendering(source_layer_key)
        if timings_ms is not None:
            timings_ms.append ((
                f"merge_apply.layer{int (layer_index)}.apply_scene",
                self._elapsed_ms (apply_started_at),
            ))
        if timings_ms is not None:
            timings_ms.append ((
                f"merge_apply.layer{int (layer_index)}.sync_text",
                0.0,
            ))
        self._runtime_store.set_current_scene(
            source_layer_key,
            scene,
        )

    def _apply_preview_scene (
        self,
        spec: render_contracts.layer_apply_spec_t,
        scene: scene_model.scene_t,
        source_layer_key: str,
        timings_ms: list [tuple [str, float]] | None,
    ) -> bool:
        if not isinstance (scene, scene_model.scene_t):
            return False
        if not str (source_layer_key or ""):
            return False
        apply_started_at = perf_counter ()
        applied = self._scene_visual_owner.apply_components(spec, scene)
        if not applied:
            applied = self._scene_visual_owner.apply(spec=spec, scene=scene)
        if timings_ms is not None:
            timings_ms.append ((
                "preview.apply_scene",
                self._elapsed_ms (apply_started_at),
            ))
        if timings_ms is not None:
            timings_ms.append ((
                "preview.sync_text",
                0.0,
            ))
        self._runtime_store.set_current_scene(
            source_layer_key,
            scene,
        )
        reserve = getattr(self._preview_visual_owner, "reserve", None)
        if callable(reserve):
            reserve(spec, scene)
        return bool (applied)

    def _rendering_pending(self, source_key: str) -> bool:
        for owner in (self._scene_visual_owner, self._preview_visual_owner):
            pending = getattr(owner, "is_preparing", None)
            if callable(pending) and pending(source_key):
                return True
        return False

    def _prepare_rendering(self, source_key: str) -> None:
        from threei.ui.common.operation_manager import operation_manager_t
        try:
            operations = operation_manager_t.get(self._viewer) if self._viewer is not None else None
        except TypeError:
            operations = None
        if operations is None:
            return
        canvas_for_source = getattr(self._scene_visual_owner, "canvas_for_source", None)
        canvas = cast("SceneCanvas | None", canvas_for_source(source_key) if callable(canvas_for_source) else None)
        if canvas is not None and not canvas.native.isValid():
            self._deferred_preparation.add(source_key)
            if self._preparation_canvas is not canvas:
                self._disconnect_preparation_canvas()
                self._preparation_canvas = canvas
                canvas.events["initialize"].connect(self._on_canvas_initialized)
            return
        self._deferred_preparation.discard(source_key)
        for label, owner in (("overlay", self._scene_visual_owner), ("preview", self._preview_visual_owner)):
            warmup = getattr(owner, "warmup", None)
            if not callable(warmup):
                continue
            steps = cast(Iterator[None], warmup(source_key))
            try:
                next(steps)
            except StopIteration:
                continue
            operations.run_gui(("observation-render", source_key, label), "Observation", steps)

    def _on_canvas_initialized(self, _event=None) -> None:
        from qtpy.QtCore import QTimer
        self._disconnect_preparation_canvas()
        QTimer.singleShot(0, self._prepare_deferred)

    def _prepare_deferred(self) -> None:
        for source_key in tuple(self._deferred_preparation):
            self._prepare_rendering(source_key)

    def _disconnect_preparation_canvas(self) -> None:
        if self._preparation_canvas is not None:
            self._preparation_canvas.events["initialize"].disconnect(self._on_canvas_initialized)
            self._preparation_canvas = None

    def remove_source (
        self,
        *,
        source_layer_key: str,
    ) -> None:
        self._deferred_preparation.discard(source_layer_key)
        session = self._preview_session
        if session is not None and session.request.source_layer_key == source_layer_key:
            self.end_preview(commit=False)
        self._preview_visual_owner.remove_source (
            source_layer_key = str (source_layer_key or ""),
        )
        self._scene_visual_owner.remove_source (
            source_layer_key = str (source_layer_key or ""),
        )

    def dispose (self) -> None:
        self._deferred_preparation.clear()
        self._disconnect_preparation_canvas()
        self.end_preview(commit=False)
        self._preview_visual_owner.dispose ()
        self._scene_visual_owner.dispose ()

    @staticmethod
    def _is_preview_visual_owner (value) -> bool:
        return all (
            callable (getattr (value, name, None))
            for name in ("apply", "remove_source", "dispose")
        )

    @staticmethod
    def _is_scene_visual_owner (value) -> bool:
        return all (
            callable (getattr (value, name, None))
            for name in ("apply", "remove_source", "dispose")
        )

    def _base_scene_for_spec (
        self,
        spec: render_contracts.layer_apply_spec_t,
    ) -> scene_model.scene_t:
        current = self._runtime_store.current_scene(self._source_layer_key(spec))
        if isinstance (current, scene_model.scene_t):
            return current
        if isinstance (spec.base_scene, scene_model.scene_t):
            return spec.base_scene
        return scene_model.scene_t.empty ()

    @staticmethod
    def _source_layer_key (
        spec: render_contracts.layer_apply_spec_t,
    ) -> str:
        source_layer_key = str(getattr(spec, "source_layer_key", "") or "").strip()
        if source_layer_key:
            return source_layer_key
        return ""

    @staticmethod
    def _elapsed_ms (started_at: float) -> float:
        try:
            return float (max (0.0, (perf_counter () - float (started_at)) * 1000.0))
        except Exception:
            return 0.0
