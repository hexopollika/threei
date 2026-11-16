from __future__ import annotations

from typing import Any


from .shared import add_form_row, create_qt_section, fallback_title_row, native_of


def create_qt_measurement_area_section(
    *,
    visible_widget: Any,
    background_widget: Any,
    width_widget: Any,
    height_widget: Any,
    weight_widget: Any,
    color_widget: Any,
) -> Any:
    section, form = create_qt_section("Measure Area")
    add_form_row(
        form,
        "Visible",
        native_of(visible_widget),
    )
    add_form_row(form, "Width", native_of(width_widget))
    add_form_row(form, "Height", native_of(height_widget))
    add_form_row(form, "Weight", native_of(weight_widget))
    add_form_row(form, "Color", native_of(color_widget))
    add_form_row(form, "Background", native_of(background_widget))
    return section


def create_fallback_measurement_area_rows(
    *,
    visible_widget: Any,
    background_widget: Any,
    width_widget: Any,
    height_widget: Any,
    weight_widget: Any,
    color_widget: Any,
) -> list[Any]:
    return [
        fallback_title_row("Measure Area"),
        visible_widget,
        background_widget,
        width_widget,
        height_widget,
        weight_widget,
        color_widget,
    ]
