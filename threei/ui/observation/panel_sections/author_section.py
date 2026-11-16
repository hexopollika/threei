from __future__ import annotations

from typing import Any


from .shared import add_form_row, create_qt_section, fallback_title_row, native_of


def create_qt_author_section(
    *,
    author_widget: Any,
    visible_widget: Any,
    background_widget: Any,
    show_display_widget: Any,
    anchor_widget: Any,
    scale_widget: Any,
    color_widget: Any,
) -> Any:
    section, form = create_qt_section("Processing")
    add_form_row(form, "Name", native_of(author_widget))
    add_form_row(
        form,
        "Visible",
        native_of(visible_widget),
    )
    add_form_row(form, "Show Display", native_of(show_display_widget))
    add_form_row(form, "Position", native_of(anchor_widget))
    add_form_row(form, "Text Scale", native_of(scale_widget))
    add_form_row(form, "Color", native_of(color_widget))
    add_form_row(form, "Background", native_of(background_widget))
    return section


def create_fallback_author_rows(
    *,
    author_widget: Any,
    visible_widget: Any,
    background_widget: Any,
    show_display_widget: Any,
    anchor_widget: Any,
    scale_widget: Any,
    color_widget: Any,
) -> list[Any]:
    return [
        fallback_title_row("Processing"),
        author_widget,
        visible_widget,
        background_widget,
        show_display_widget,
        anchor_widget,
        scale_widget,
        color_widget,
    ]
