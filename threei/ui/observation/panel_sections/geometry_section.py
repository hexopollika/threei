from __future__ import annotations
from typing import TYPE_CHECKING
from .shared import add_form_row, create_qt_section, fallback_title_row, native_of
if TYPE_CHECKING:
    from threei.ui.observation.panel_widgets import observation_panel_layout_widgets_t


def create_qt_geometry_section(layout: observation_panel_layout_widgets_t):
    widgets = layout.geometry_block_widgets
    section, form = create_qt_section("Geometry")
    add_form_row(form, "Visible", native_of(widgets.visible_widget))
    add_form_row(form, "Position", native_of(widgets.anchor_widget))
    add_form_row(form, "Text Scale", native_of(layout.geometry_text_scale_widget))
    add_form_row(form, "Scale", native_of(widgets.scale_widget))
    add_form_row(form, "Weight", native_of(layout.geometry_weight_widget))
    for label, widget in _colors(layout):
        add_form_row(form, label, native_of(widget))
    add_form_row(form, "Background", native_of(widgets.background_widget))
    return section


def create_fallback_geometry_rows(layout: observation_panel_layout_widgets_t):
    widgets = layout.geometry_block_widgets
    rows = [fallback_title_row("Geometry"), widgets.visible_widget, widgets.background_widget,
            widgets.anchor_widget, layout.geometry_text_scale_widget, widgets.scale_widget, layout.geometry_weight_widget]
    for label, widget in _colors(layout):
        widget.label = label
        rows.append(widget)
    return rows


def _colors(layout: observation_panel_layout_widgets_t):
    colors = layout.color_widgets
    return (("Coma Color", colors.geometry_coma), ("Orbit Color", colors.geometry_orbit),
            ("Sun Color", colors.geometry_sun))


def create_qt_geometry_info_section(layout: observation_panel_layout_widgets_t):
    widgets = layout.geometry_info_block_widgets
    section, form = create_qt_section("Geometry info")
    for label, widget in (("Visible", widgets.visible_widget), ("Position", widgets.anchor_widget),
                          ("Text Scale", widgets.scale_widget), ("Color", layout.color_widgets.geometry_text)):
        add_form_row(form, label, native_of(widget))
    add_form_row(form, "Background", native_of(widgets.background_widget))
    return section


def create_fallback_geometry_info_rows(layout: observation_panel_layout_widgets_t):
    widgets = layout.geometry_info_block_widgets
    return [fallback_title_row("Geometry info"), widgets.visible_widget, widgets.background_widget, widgets.anchor_widget,
            widgets.scale_widget, layout.color_widgets.geometry_text]


def create_qt_ecliptic_section(layout: observation_panel_layout_widgets_t):
    widgets = layout.ecliptic_block_widgets
    section, form = create_qt_section("Geometry side")
    for label, widget in (("Visible", widgets.visible_widget),
                          ("Text Scale", layout.ecliptic_text_scale_widget),
                          ("Weight", layout.ecliptic_weight_widget)):
        add_form_row(form, label, native_of(widget))
    add_form_row(form, "Background", native_of(widgets.background_widget))
    return section


def create_fallback_ecliptic_rows(layout: observation_panel_layout_widgets_t):
    widgets = layout.ecliptic_block_widgets
    return [fallback_title_row("Geometry side"), widgets.visible_widget, widgets.background_widget,
            layout.ecliptic_text_scale_widget, layout.ecliptic_weight_widget]
