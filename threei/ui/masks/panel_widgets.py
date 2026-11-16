# Copyright (c) 2026 Sattarov T.N.
# Licensed under the MIT License
from __future__ import annotations

from magicgui.widgets import CheckBox, ComboBox, Container, FloatSlider, LineEdit, PushButton
from qtpy.QtWidgets import QFormLayout, QHBoxLayout, QVBoxLayout, QWidget

from threei.ui.masks.auto import DEFAULT_AUTO_SIGMA_THRESHOLD


DEFAULT_MASK_WIDTH_PX = 64.0
DEFAULT_MASK_HEIGHT_PX = 64.0
AUTO_SIGMA_THRESHOLD_MIN = 2.0
AUTO_SIGMA_THRESHOLD_MAX = 12.0
AUTO_SIGMA_THRESHOLD_STEP = 0.5


class image_mask_panel_widgets_t:
    def __init__(self):
        self.panel = Container(layout="vertical")
        self.layer_combo = ComboBox(
            name="layer",
            label="Layer",
            choices=[("no image", None)],
            value=None,
        )
        self.show_masks = CheckBox(
            name="show_masks",
            label="Show masks",
            value=True,
        )
        self.mask_combo = ComboBox(
            name="mask",
            label="Mask",
            choices=[("no masks", "")],
            value="",
        )
        self.auto_mode = ComboBox(
            name="auto_mode",
            label="Auto mode",
            choices=[
                ("Objects", "objects"),
                ("Trails", "trails"),
                ("Both", "both"),
            ],
            value="objects",
        )
        self.auto_threshold_sigma = FloatSlider(
            name="auto_threshold_sigma",
            label="Threshold, σ",
            min=AUTO_SIGMA_THRESHOLD_MIN,
            max=AUTO_SIGMA_THRESHOLD_MAX,
            step=AUTO_SIGMA_THRESHOLD_STEP,
            value=DEFAULT_AUTO_SIGMA_THRESHOLD,
            tracking=False,
        )
        self.enabled = CheckBox(
            name="enabled",
            label="Enabled",
            value=True,
        )
        self.name = LineEdit(
            name="name",
            label="Name",
            value="",
        )
        self.name.native.setMaxLength(64)
        self.width_px = FloatSlider(
            name="width_px",
            label="Width",
            min=1.0,
            max=2048.0,
            step=1.0,
            value=DEFAULT_MASK_WIDTH_PX,
            tracking=True,
        )
        self.height_px = FloatSlider(
            name="height_px",
            label="Height",
            min=1.0,
            max=2048.0,
            step=1.0,
            value=DEFAULT_MASK_HEIGHT_PX,
            tracking=True,
        )
        self.angle_deg = FloatSlider(
            name="angle_deg",
            label="Angle",
            min=-90.0,
            max=90.0,
            step=1.0,
            value=0.0,
            tracking=True,
        )
        self.add_button = PushButton(text="Add")
        self.auto_button = PushButton(text="Auto")
        self.delete_button = PushButton(text="Delete")
        self.edit_button = PushButton(text="Edit")

    @classmethod
    def create(cls) -> "image_mask_panel_widgets_t":
        widgets = cls()
        widgets._build_layout()
        return widgets

    def _build_layout(self) -> None:
        native_layout = self.panel.native.layout()
        native_layout.setContentsMargins(0, 0, 0, 0)
        native_layout.setSpacing(6)

        form_layout = QFormLayout()
        form_layout.setContentsMargins(0, 0, 0, 0)
        form_layout.setSpacing(6)
        for label, widget in (
            ("Layer", self.layer_combo),
            ("Show masks", self.show_masks),
            ("Mask", self.mask_combo),
            ("Name", self.name),
            ("Enabled", self.enabled),
            ("Width", self.width_px),
            ("Height", self.height_px),
            ("Angle", self.angle_deg),
            ("Auto mode", self.auto_mode),
            ("Threshold, σ", self.auto_threshold_sigma),
        ):
            form_layout.addRow(str(label), widget.native)
        native_layout.addLayout(form_layout)

        button_row = QWidget()
        button_layout = QHBoxLayout(button_row)
        button_layout.setContentsMargins(0, 0, 0, 0)
        button_layout.setSpacing(6)
        for widget in (
            self.add_button,
            self.auto_button,
            self.delete_button,
            self.edit_button,
        ):
            button_layout.addWidget(widget.native)
        native_layout.addWidget(button_row)

        filler = QWidget()
        filler_layout = QVBoxLayout(filler)
        filler_layout.setContentsMargins(0, 0, 0, 0)
        filler_layout.addStretch(1)
        native_layout.addWidget(filler)


__all__ = [
    "AUTO_SIGMA_THRESHOLD_MAX",
    "AUTO_SIGMA_THRESHOLD_MIN",
    "AUTO_SIGMA_THRESHOLD_STEP",
    "DEFAULT_MASK_HEIGHT_PX",
    "DEFAULT_MASK_WIDTH_PX",
    "image_mask_panel_widgets_t",
]
