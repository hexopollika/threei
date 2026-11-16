# Copyright (c) 2026 Sattarov T.N.
# Licensed under the MIT License
from __future__ import annotations

from napari.layers import Image
from qtpy.QtCore import Qt
from qtpy.QtWidgets import QHBoxLayout, QLabel, QStyle, QToolButton, QVBoxLayout, QWidget

from threei.ui.common.dock import (
    place_dock_before,
    rebalance_visible_docks_by_content,
)
from threei.ui.common.viewer_component_base import viewer_component_t
from threei.ui.layer_controls.contrast_model import (
    contrast_control_model_t,
    contrast_control_state_t,
)
from threei.ui.layer_controls.contrast_popup import (
    contrast_control_popup_t,
    contrast_control_slider_t,
)
from threei.ui.layer_controls.contrast_scale import (
    contrast_control_scale_t,
    format_contrast_value,
)


class contrast_control_widgets_t:
    def __init__(
        self,
        *,
        on_ticks_changed,
        on_reset_requested,
    ):
        self._on_ticks_changed = on_ticks_changed
        self._on_reset_requested = on_reset_requested
        self._syncing = False

        self.widget = QWidget()
        layout = QVBoxLayout(self.widget)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)

        self.slider = contrast_control_slider_t(Qt.Horizontal)
        self.slider.setRange(0, 1)
        self.slider.setValue((0, 1))
        self.slider.setToolTip("Right click for wide levels control")

        self.low_label = QLabel("")
        self.high_label = QLabel("")
        self.reset_button = QToolButton()
        self.reset_button.setAutoRaise(True)
        self.reset_button.setToolTip("Reset contrast")
        try:
            icon = self.widget.style().standardIcon(QStyle.SP_BrowserReload)
            self.reset_button.setIcon(icon)
        except Exception:
            self.reset_button.setText("reset")

        value_layout = QHBoxLayout()
        value_layout.setContentsMargins(0, 0, 0, 0)
        value_layout.setSpacing(6)
        value_layout.addWidget(self.low_label)
        value_layout.addStretch(1)
        value_layout.addWidget(self.high_label)
        value_layout.addWidget(self.reset_button)

        layout.addWidget(self.slider)
        layout.addLayout(value_layout)

        self.popup = contrast_control_popup_t(
            self.widget,
            on_ticks_changed=self._on_ticks_changed,
        )
        self.slider.valueChanged.connect(self._on_slider_value_changed)
        self.slider.popup_requested.connect(self._on_popup_requested)
        self.reset_button.clicked.connect(self._on_reset_button_clicked)
        self.set_state(contrast_control_state_t(enabled=False))

    def set_state(self, state: contrast_control_state_t) -> None:
        scale = state.scale
        ticks = state.ticks
        enabled = bool(state.enabled and scale is not None and ticks is not None)
        self.popup.set_state(state)
        self._syncing = True
        try:
            self.slider.setEnabled(enabled)
            self.reset_button.setEnabled(enabled)
            if not enabled:
                self.low_label.setText("")
                self.high_label.setText("")
                return
            self.slider.setRange(scale.tick_min, scale.tick_max)
            self.slider.setValue(tuple(int(value) for value in ticks))
            self.set_value_labels(scale, ticks)
        finally:
            self._syncing = False

    def set_value_labels(
        self,
        scale: contrast_control_scale_t,
        ticks: tuple[int, int],
    ) -> None:
        limits = scale.limits_for_ticks(ticks)
        self.low_label.setText(format_contrast_value(limits[0]))
        self.high_label.setText(format_contrast_value(limits[1]))
        self.popup.set_value_labels(scale, ticks)

    def close_popup(self) -> None:
        self.popup.close()

    def cleanup(self) -> None:
        try:
            self.slider.valueChanged.disconnect(self._on_slider_value_changed)
        except Exception:
            pass
        try:
            self.slider.popup_requested.disconnect(self._on_popup_requested)
        except Exception:
            pass
        try:
            self.reset_button.clicked.disconnect(self._on_reset_button_clicked)
        except Exception:
            pass
        self.popup.cleanup()

    def _on_slider_value_changed(self, value) -> None:
        if self._syncing:
            return
        ticks = self._ticks_from_slider_value(value)
        if ticks is None:
            return
        self._on_ticks_changed(ticks)

    def _on_reset_button_clicked(self, checked=False) -> None:
        del checked
        if self._syncing:
            return
        self._on_reset_requested()

    def _on_popup_requested(self) -> None:
        if self._syncing or not self.slider.isEnabled():
            return
        self.popup.show_at_window_top(self.widget.window())

    @staticmethod
    def _ticks_from_slider_value(value) -> tuple[int, int] | None:
        if not isinstance(value, (tuple, list)) or len(value) < 2:
            return None
        try:
            return (int(value[0]), int(value[1]))
        except Exception:
            return None


class contrast_control_panel_controller_t(viewer_component_t):
    def __init__(self, viewer):
        self.viewer = viewer
        self._disposed = False
        self._active_layer = None
        self._scale: contrast_control_scale_t | None = None
        self._viewer_event_connections: list[tuple[object, object]] = []
        self._layer_event_connections: list[tuple[object, object]] = []
        self.model = contrast_control_model_t()
        self.widgets = contrast_control_widgets_t(
            on_ticks_changed=self._on_ticks_changed,
            on_reset_requested=self._on_reset_requested,
        )
        self.panel = self.widgets.widget
        self.dock = self.viewer.window.add_dock_widget(
            self.panel,
            area="left",
            name="levels",
        )
        qt_window = getattr(self.viewer.window, "_qt_window", None)
        place_dock_before(
            qt_window,
            self.dock,
            reference_object_names=("layer controls", "layer list"),
        )
        rebalance_visible_docks_by_content(qt_window, area="left")
        self._connect_viewer_events()
        self._sync_from_active_layer()

        qt_window = getattr(self.viewer.window, "_qt_window", None)
        if qt_window is not None:
            try:
                qt_window.destroyed.connect(self._on_window_destroyed)
            except Exception:
                pass

    def cleanup(self) -> None:
        if self._disposed:
            return
        self._disposed = True
        type(self).clear(self.viewer)
        self._disconnect_viewer_events()
        self._disconnect_layer_events()
        self.widgets.cleanup()
        self._active_layer = None
        self._scale = None
        close_dock = getattr(self.dock, "close", None)
        if callable(close_dock):
            try:
                close_dock()
            except Exception:
                pass

    def dispose(self):
        self.cleanup()

    def _connect_viewer_events(self) -> None:
        layers = getattr(self.viewer, "layers", None)
        if layers is None:
            return
        selection = getattr(layers, "selection", None)
        selection_events = getattr(selection, "events", None)
        self._connect_event(
            getattr(selection_events, "active", None),
            self._on_active_layer_changed,
            self._viewer_event_connections,
        )
        layer_events = getattr(layers, "events", None)
        self._connect_event(
            getattr(layer_events, "removed", None),
            self._on_layer_removed,
            self._viewer_event_connections,
        )
        self._connect_event(
            getattr(layer_events, "inserted", None),
            self._on_layers_changed,
            self._viewer_event_connections,
        )

    def _disconnect_viewer_events(self) -> None:
        self._disconnect_events(self._viewer_event_connections)

    def _connect_layer_events(self, layer) -> None:
        events = getattr(layer, "events", None)
        self._connect_event(
            getattr(events, "contrast_limits", None),
            self._on_active_layer_limits_changed,
            self._layer_event_connections,
        )
        for event_name in ("contrast_limits_range", "data"):
            self._connect_event(
                getattr(events, event_name, None),
                self._on_active_layer_scale_changed,
                self._layer_event_connections,
            )

    def _disconnect_layer_events(self) -> None:
        self._disconnect_events(self._layer_event_connections)

    @staticmethod
    def _connect_event(event, callback, store: list[tuple[object, object]]) -> None:
        connect = getattr(event, "connect", None)
        if not callable(connect):
            return
        try:
            connect(callback)
        except Exception:
            return
        store.append((event, callback))

    @staticmethod
    def _disconnect_events(store: list[tuple[object, object]]) -> None:
        for event, callback in list(store):
            disconnect = getattr(event, "disconnect", None)
            if callable(disconnect):
                try:
                    disconnect(callback)
                except Exception:
                    pass
        store.clear()

    def _on_window_destroyed(self, event=None) -> None:
        del event
        self.cleanup()

    def _on_active_layer_changed(self, event=None) -> None:
        del event
        self._sync_from_active_layer()

    def _on_layers_changed(self, event=None) -> None:
        del event
        self._sync_from_active_layer()

    def _on_layer_removed(self, event=None) -> None:
        removed_layer = getattr(event, "value", None)
        if removed_layer is self._active_layer:
            self._set_active_layer(None)
            return
        self._sync_from_active_layer()

    def _on_active_layer_limits_changed(self, event=None) -> None:
        del event
        self._sync_panel(rebuild_scale=False)

    def _on_active_layer_scale_changed(self, event=None) -> None:
        del event
        self._sync_panel(rebuild_scale=True)

    def _sync_from_active_layer(self) -> None:
        self._set_active_layer(self._current_active_image_layer())

    def _set_active_layer(self, layer) -> None:
        if layer is self._active_layer:
            self._sync_panel(rebuild_scale=False)
            return
        self.widgets.close_popup()
        self._disconnect_layer_events()
        self._active_layer = layer
        if self._active_layer is not None:
            self._connect_layer_events(self._active_layer)
        self._sync_panel(rebuild_scale=True)

    def _sync_panel(self, *, rebuild_scale: bool = False) -> None:
        if self._disposed:
            return
        if rebuild_scale or self._scale is None:
            state = self.model.state_for_layer(self._active_layer)
            self._scale = state.scale
        else:
            state = self.model.state_for_scale(self._active_layer, self._scale)
        self.widgets.set_state(state)
        self._set_dock_visible(self._active_layer is not None)

    def _on_ticks_changed(self, ticks: tuple[int, int]) -> None:
        if self._disposed or self._active_layer is None or self._scale is None:
            return
        applied = self.model.apply_ticks_to_layer(
            self._active_layer,
            self._scale,
            ticks,
        )
        if applied is None:
            self._sync_panel()
            return
        self.widgets.set_value_labels(self._scale, ticks)

    def _on_reset_requested(self) -> None:
        if self._disposed or self._active_layer is None or self._scale is None:
            return
        self.model.reset_layer_limits(self._active_layer, self._scale)
        self._sync_panel()

    def _current_active_image_layer(self):
        layers = getattr(self.viewer, "layers", None)
        selection = getattr(layers, "selection", None)
        active = getattr(selection, "active", None)
        return active if isinstance(active, Image) else None

    def _set_dock_visible(self, visible: bool) -> None:
        set_visible = getattr(self.dock, "setVisible", None)
        if callable(set_visible):
            try:
                set_visible(bool(visible))
            except Exception:
                pass


def setup_contrast_controls(viewer):
    return contrast_control_panel_controller_t.setup(viewer)


__all__ = [
    "contrast_control_panel_controller_t",
    "contrast_control_widgets_t",
    "setup_contrast_controls",
]
