from __future__ import annotations

from typing import Any


from .shared import add_form_row, create_qt_section, fallback_title_row, native_of


def create_qt_measurement_labels_section(
    *,
    visible_widget: Any,
    background_widget: Any,
    anchor_widget: Any,
    scale_widget: Any,
    color_widget: Any,
) -> Any:
    section, form = create_qt_section("Measure Labels")
    add_form_row(
        form,
        "Visible",
        native_of(visible_widget),
    )
    add_form_row(form, "Position", native_of(anchor_widget))
    add_form_row(form, "Text Scale", native_of(scale_widget))
    add_form_row(form, "Color", native_of(color_widget))
    add_form_row(form, "Background", native_of(background_widget))
    return section


def create_fallback_measurement_labels_rows(
    *,
    visible_widget: Any,
    background_widget: Any,
    anchor_widget: Any,
    scale_widget: Any,
    color_widget: Any,
) -> list[Any]:
    return [
        fallback_title_row("Measure Labels"),
        visible_widget,
        background_widget,
        anchor_widget,
        scale_widget,
        color_widget,
    ]
