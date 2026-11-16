# Copyright (c) 2026 Sattarov T.N.
# Licensed under the MIT License
from __future__ import annotations

from typing import Callable, Optional

import numpy as np

from threei.observation.overlay.scene.text_layout import observation_text_block_layout_t
from threei.observation.overlay.visual.text_style import normalized_text_base_size_px, qt_text_metrics_cache_t
from threei.observation.overlay.scene.block_bounds import bounds_t
from threei.observation.overlay.scene_model import text_item_t
from threei.observation.overlay.visual.vispy_text_policy import (
    DEFAULT_OBSERVATION_VISPY_TEXT_POLICY,
    observation_vispy_text_policy_t,
)


class observation_hud_text_metrics_t:
    def __init__ (
        self,
        *,
        font_family_resolver: Optional[Callable[[], str]] = None,
        text_dpi_resolver: Callable[[], float] | None = None,
        text_policy: observation_vispy_text_policy_t = DEFAULT_OBSERVATION_VISPY_TEXT_POLICY,
        text_height_guard: float = 1.0,
        text_width_guard: float = 1.22,
        processing_text_scale: float = 1.0,
    ):
        self._font_family_resolver = (
            font_family_resolver
            if callable (font_family_resolver)
            else (lambda: "Michroma")
        )
        self._text_policy = text_policy
        self._text_dpi_resolver = text_dpi_resolver
        self._background_metrics = qt_text_metrics_cache_t(font_family_resolver=self._font_family_resolver, bold=True)
        self._text_height_guard = self._finite_positive (
            text_height_guard,
            fallback = 1.0,
        )
        self._text_width_guard = self._finite_positive (
            text_width_guard,
            fallback = 1.22,
        )
        self._processing_text_scale = self._finite_positive (
            processing_text_scale,
            fallback = 1.0,
        )
        self._hud_text_layout = observation_text_block_layout_t (
            font_family_resolver = self._font_family_resolver,
            bold = True,
            text_height_resolver = self.vispy_text_height_px,
        )

    def estimate_text_block_size_yx_px (
        self,
        text: str,
        *,
        text_scale: float = 1.0,
        preserve_vertical_whitespace: bool = False,
    ) -> tuple [float, float]:
        raw_text = str (text or "")
        if not bool (preserve_vertical_whitespace):
            raw_text = raw_text.strip ()
        scale = self._finite_positive (text_scale, fallback = 1.0)
        width_px, height_px = self._hud_text_layout.estimate_block_size_px (
            raw_text,
            text_scale = scale,
            preserve_vertical_whitespace = bool (preserve_vertical_whitespace),
        )
        return self._guarded_text_size_yx_px (
            float (height_px),
            float (width_px),
        )

    def background_text_bounds(self, item: text_item_t, global_scale: float) -> bounds_t:
        scale = global_scale * item.text_scale
        height, width = self.estimate_text_block_size_yx_px(item.text, text_scale=scale)
        dpi = self._finite_positive(self._text_dpi_resolver() if self._text_dpi_resolver else 96.0, fallback=96.0)
        metrics = self._background_metrics.metrics_or_none(scale=scale)
        if metrics is not None:
            # The old layout estimate uses a fixed line factor. Backgrounds must
            # cover multiline glyphs at the actual Vispy canvas DPI instead.
            ratio = dpi / float(metrics.fontDpi())
            lines = item.text.split("\n")
            glyph_height = max(float(metrics.height()), float(metrics.tightBoundingRect("ÅÉÑŐjgpqy").height()))
            height = max(height, len(lines) * glyph_height * ratio * self._text_policy.line_height)
            width = max(width, max(float(metrics.horizontalAdvance(line)) for line in lines) * ratio)
        # Vispy's SDF quad has an 8/64-em transparent border around glyphs.
        slop = self.normalized_text_base_size_px(scale) * dpi / 72.0 / 8.0
        top = 0.0 if str(item.anchor_y).strip().lower() == "bottom" else -height
        return bounds_t((top-slop, -slop), (top+height+slop, width+slop))

    def estimate_measurement_text_hud_size_yx_px (
        self,
        *,
        size_text: str = "",
        processing_text: str = "",
        text_scale: float = 1.0,
    ) -> tuple [float, float]:
        scale = self._finite_positive (text_scale, fallback = 1.0)
        raw_size_text = str (size_text or "").strip ()
        raw_processing_text = str (processing_text or "").strip ()
        processing_scale = float (scale) * float (self._processing_text_scale)
        size_width_px, size_height_px = self._hud_text_layout.estimate_block_size_px (
            raw_size_text,
            text_scale = scale,
        )
        processing_width_px, processing_height_px = self._hud_text_layout.estimate_block_size_px (
            raw_processing_text,
            text_scale = processing_scale,
        )
        scaled_size_width = float (size_width_px)
        scaled_size_height = float (size_height_px) if raw_size_text else 0.0
        scaled_processing_width = float (processing_width_px)
        scaled_processing_height = float (processing_height_px) if raw_processing_text else 0.0
        return self._guarded_text_size_yx_px (
            float (scaled_size_height + scaled_processing_height),
            float (max (scaled_size_width, scaled_processing_width)),
        )

    def vispy_text_height_px (
        self,
        text: str,
        text_scale: float,
        preserve_vertical_whitespace: bool,
    ) -> float:
        return self._text_policy.text_height_px (
            str (text or ""),
            font_family = self.current_text_font_family (),
            text_scale = float (text_scale),
            preserve_vertical_whitespace = bool (preserve_vertical_whitespace),
            base_size_px = float (observation_text_block_layout_t.FONT_SIZE_PX),
        )

    def current_text_font_family (self) -> str:
        family = str (self._font_family_resolver () or "Michroma")
        if family:
            return family
        return "Michroma"

    def normalized_text_base_size_px (self, text_scale: float = 1.0) -> float:
        return normalized_text_base_size_px (
            self.current_text_font_family (),
            base_size_px = float (observation_text_block_layout_t.FONT_SIZE_PX) * float (text_scale),
        )

    def _guarded_text_size_yx_px (
        self,
        height_px: float,
        width_px: float,
    ) -> tuple [float, float]:
        guarded_height = self._finite_positive (height_px, fallback = 1.0) * float (self._text_height_guard)
        guarded_width = self._finite_positive (width_px, fallback = 1.0) * float (self._text_width_guard)
        return float (guarded_height), float (guarded_width)

    @staticmethod
    def _finite_positive (
        value,
        *,
        fallback: float,
    ) -> float:
        try:
            resolved = float (value)
        except Exception:
            return float (fallback)
        if not np.isfinite (resolved) or resolved <= 0.0:
            return float (fallback)
        return float (resolved)
