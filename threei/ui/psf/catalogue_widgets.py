"""Gaia service state is separate from astrometric registration quality."""
from qtpy.QtWidgets import QGroupBox, QVBoxLayout, QLabel, QPushButton


class catalogue_panel_widgets_t:
    def __init__(self):
        self.group = QGroupBox("Gaia DR3")
        layout = QVBoxLayout(self.group)
        self.advanced = QGroupBox("Additional settings")
        self.advanced.setCheckable(True)
        self.advanced.setChecked(False)
        advanced_layout = QVBoxLayout(self.advanced)
        self.refresh = QPushButton("Request Gaia again")
        self.refresh.setToolTip("Request the current frame field again, bypassing the cache.")
        self.refresh.setVisible(False)
        self.advanced.toggled.connect(self.refresh.setVisible)
        advanced_layout.addWidget(self.refresh)
        self.status = QLabel("Not requested")
        self.status.setWordWrap(True)
        self.geometry = QLabel("Geometry: not inspected")
        self.geometry.setWordWrap(True)
        layout.addWidget(self.status)
        layout.addWidget(self.geometry)
        layout.addWidget(self.advanced)
