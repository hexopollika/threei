"""Explicit master selection and new-file export; original layer stays intact."""
from __future__ import annotations

from functools import partial
from pathlib import Path

from qtpy.QtWidgets import QDialog, QDialogButtonBox, QFileDialog, QFormLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton

from .calibration_export import calibrate_gmos_file
from .operations import operation_request_t, submit


class calibration_dialog_t(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle('GMOS calibration')
        layout = QFormLayout(self)
        note = QLabel('Select processed native-amplifier masters. Leave both blank for overscan/gain only.\n'
                      'A flat requires a bias. The source layer and original FITS remain unchanged.')
        note.setWordWrap(True);layout.addRow(note)
        self.bias = QLineEdit();self.flat = QLineEdit()
        for label, field in (('Master bias', self.bias), ('Normalized flat', self.flat)):
            row = QHBoxLayout();row.addWidget(field)
            button = QPushButton('Browse…');button.clicked.connect(partial(self._browse, field));row.addWidget(button)
            layout.addRow(label, row)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept);buttons.rejected.connect(self.reject);layout.addRow(buttons)

    def _browse(self, field):
        path, _ = QFileDialog.getOpenFileName(self, 'Select processed master', '', 'FITS (*.fits *.fit *.fts)')
        if path:
            field.setText(path)


class calibration_controller_t:
    def __init__(self, viewer, button, status, selected):
        self.viewer, self.button, self.status, self.selected = viewer, button, status, selected
        self.disposed = False
        button.clicked.connect(self.run)

    def dispose(self):
        self.disposed = True
        self.button.clicked.disconnect(self.run)

    def run(self):
        selection = self.selected()
        if selection is None:
            return
        dialog = calibration_dialog_t(self.button.window())
        try:
            if dialog.exec() != QDialog.DialogCode.Accepted:
                return
            bias, flat = dialog.bias.text().strip() or None, dialog.flat.text().strip() or None
        finally:
            dialog.deleteLater()
        suggested = str(Path(selection.path).with_name(Path(selection.path).stem+'_calibrated.fits'))
        output, _ = QFileDialog.getSaveFileName(self.button.window(), 'Save new calibrated FITS', suggested, 'FITS (*.fits)')
        if not output:
            return
        self.button.setEnabled(False)
        submit(self.viewer, operation_request_t(('fits-calibration', id(self)), 'Calibrating GMOS',
            partial(calibrate_gmos_file, selection.path, output, bias=bias, flat=flat),
            partial(self._finished, output), self._failed, self._cancelled, modal=True))

    def _finished(self, output, report):
        if not self.disposed:
            self.button.setEnabled(True)
            self.status.setText(f"Saved {output}\nCalibration: {report['status']}. Open this FITS for processing.")

    def _failed(self, exc):
        if not self.disposed:
            self.button.setEnabled(True);self.status.setText(f'Calibration failed: {exc}')

    def _cancelled(self):
        if not self.disposed:
            self.button.setEnabled(True);self.status.setText('Calibration cancelled')
