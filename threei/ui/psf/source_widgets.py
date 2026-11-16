"""Native PSF frame table: check for processing, select a row for inspection."""
from qtpy.QtCore import Qt
from qtpy.QtWidgets import (
    QVBoxLayout, QHBoxLayout, QLabel, QTableWidget, QAbstractItemView,
    QHeaderView, QPushButton, QWidget, QTableWidgetItem, QGroupBox,
)

from threei.ui.psf.options_display import options_delegate_t


class source_panel_widgets_t(QWidget):
    def __init__(self):
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.frames = QTableWidget(0, 7)
        for column, title in enumerate(('Run', 'Frame', 'Filter', 'Status', 'Stars', 'MFSR PSF', 'Options')):
            item = QTableWidgetItem(title)
            item.setToolTip({'Stars': 'Accepted / fitted profiles',
                             'Options': 'R: reconstruction; C: full common PSF for MFSR; E: extended PSF search. Settings only.',
                             'MFSR PSF': 'Current target kernel readiness, shared with MFSR',
                             'Run': 'Check to include in the calculation; select a frame row to edit its settings',
                             'Status': 'Diagnostics completion; does not imply target PSF availability'}.get(title, title))
            self.frames.setHorizontalHeaderItem(column, item)
        self.frames.setItemDelegateForColumn(6, options_delegate_t(self.frames))
        self.frames.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.frames.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.frames.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.frames.setSortingEnabled(False)
        self.frames.setColumnHidden(2, True)
        self.frames.setColumnHidden(3, True)
        self.frames.verticalHeader().hide()
        self.frames.verticalHeader().setDefaultSectionSize(40)
        self.frames.setWordWrap(True)
        self.frames.setMinimumHeight(140)
        self.frames.setMaximumHeight(240)
        self.frames.setMinimumWidth(0)
        header = self.frames.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        for column, width in ((0, 28), (2, 45), (3, 86), (4, 45), (5, 100), (6, 86)):
            self.frames.setColumnWidth(column, width)
        self.frames.setToolTip('Check frames to process. Select any row to inspect its settings and results.')
        hint = QLabel('Select a row to edit that frame. Check Run to include it in the calculation.')
        hint.setWordWrap(True)
        layout.addWidget(hint)
        layout.addWidget(self.frames)
        row = QHBoxLayout()
        self.select_all = QPushButton('Check all')
        self.clear = QPushButton('Uncheck all')
        self.select_all.setToolTip('Check every frame for processing; keep the inspected frame.')
        self.clear.setToolTip('Uncheck every frame; keep the inspected frame and its results.')
        row.addWidget(self.select_all)
        row.addWidget(self.clear)
        layout.addLayout(row)
        self.count = QLabel('No source FITS frames.')
        self.count.setWordWrap(True)
        layout.addWidget(self.count)
        self.detail = QLabel("Select a frame to inspect its settings and results.")
        self.detail.setTextFormat(Qt.TextFormat.PlainText)
        self.detail.setWordWrap(True)

        self.psf_group = QGroupBox('Target PSF')
        psf_layout = QVBoxLayout(self.psf_group)
        self.psf_reason = QLabel()
        self.psf_reason.setTextFormat(Qt.TextFormat.PlainText)
        self.psf_reason.setWordWrap(True)
        psf_layout.addWidget(self.psf_reason)
        self.psf_group.hide()

        self.evidence_group = QGroupBox('PSF evidence')
        evidence_layout = QVBoxLayout(self.evidence_group)
        self.evidence = QLabel()
        self.evidence.setTextFormat(Qt.TextFormat.PlainText)
        self.evidence.setWordWrap(True)
        evidence_layout.addWidget(self.evidence)
        self.evidence_group.hide()

        self.kernel_variation_group = QGroupBox('Kernel variation')
        variation_layout = QVBoxLayout(self.kernel_variation_group)
        self.kernel_variation = QLabel()
        self.kernel_variation.setTextFormat(Qt.TextFormat.PlainText)
        self.kernel_variation.setWordWrap(True)
        variation_layout.addWidget(self.kernel_variation)
        self.kernel_variation_group.hide()
