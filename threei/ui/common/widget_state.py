"""Portable values of editable controls; live objects and callbacks are excluded."""

from __future__ import annotations

from magicgui.widgets import Container, Label, PushButton, Widget
from qtpy.QtWidgets import QTabWidget

from threei.ui.common.json_data import SKIP, json_safe


def controls(widget):
    found = {}
    if isinstance(widget, Container):
        for child in widget:
            if isinstance(child, Widget):
                found[child.name] = child
    for name, child in vars(widget).items():
        if isinstance(child, Widget) and not name.startswith("_"):
            found[name] = child
    return {
        name: child
        for name, child in found.items()
        if not isinstance(child, (Label, PushButton, Container))
        and hasattr(child, "value")
    }


def snapshot(widget) -> dict:
    values = []
    for name, child in controls(widget).items():
        value = json_safe(child.value)
        if value is SKIP:
            raise ValueError(f"Cannot save control {name}")
        values.append([name, value])
    return {
        "values": values,
        "tabs": [tab.currentIndex() for tab in widget.native.findChildren(QTabWidget)],
    }


def restore(widget, state: dict) -> None:
    available = controls(widget)
    tabs = widget.native.findChildren(QTabWidget)
    for tab, index in zip(tabs, state.get("tabs", [])):
        tab.setCurrentIndex(int(index))
    values = state.get("values", [])
    # Presets can change other controls; restore explicit values afterwards.
    values = sorted(values, key=lambda pair: 0 if "preset" in pair[0] else 1)
    for name, value in values:
        if name not in available:
            raise ValueError(f"Saved control is unavailable: {name}")
        available[name].value = value
