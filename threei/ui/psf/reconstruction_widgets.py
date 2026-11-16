"""Per-frame reconstruction settings and conditional metadata display."""
from typing import cast, Literal

from qtpy.QtCore import Signal, QSignalBlocker  # pyright: ignore[reportPrivateImportUsage]
from qtpy.QtWidgets import QGroupBox, QFormLayout, QCheckBox, QComboBox, QDoubleSpinBox

from threei.ui.psf.qt_cleanup import disconnect

from threei.processing.reconstruction.models import options_t


class reconstruction_widgets_t(QGroupBox):
    changed = Signal()

    def __init__(self):
        super().__init__('Reconstruction (experimental)')
        self._disposed = False
        form = QFormLayout(self)
        form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        self.enabled = QCheckBox('Enable reconstruction')
        self.extended_search = QCheckBox('Extended PSF search')
        self.extended_search.setToolTip('Additional same-cohort starts from nested 41x41 windows. '
                                       'Slower; unavailable without distinct nested windows. '
                                       'Does not certify the global minimum or PSF at the comet.')
        self.export_common = QCheckBox('Use full common PSF for MFSR')
        self.export_common.setToolTip('Explicit experimental transfer to the comet. Fold previews remain diagnostics. Spatial support is not certification.')
        self.motion = QComboBox()
        self.motion.addItem('Fixed motion', 'fixed')
        self.motion.addItem('Refine from stars', 'refine')
        self.equinox = QComboBox()
        self.equinox.addItem('Automatic / assumed J2000', False)
        self.equinox.addItem('Manual FK5 equinox', True)
        self.year = QDoubleSpinBox()
        self.year.setRange(1800, 2200)
        self.year.setDecimals(4)
        self.year.setValue(2000)
        self.equinox.setToolTip('Confirmed rate equinox first. Missing FK5 equinox: conditional J2000 assumption. '
                                'Does not repair unknown units or frames. Not selected from fit quality.')
        form.addRow(self.enabled)
        form.addRow(self.export_common)
        form.addRow(self.extended_search)
        form.addRow('Motion', self.motion)
        form.addRow('Rate equinox', self.equinox)
        form.addRow('Julian year', self.year)
        self.enabled.toggled.connect(self._changed)
        self.extended_search.toggled.connect(self._changed)
        self.export_common.toggled.connect(self._changed)
        self.motion.currentIndexChanged.connect(self._changed)
        self.equinox.currentIndexChanged.connect(self._changed)
        self.year.valueChanged.connect(self._changed)
        self._sync()

    def _sync(self):
        self.export_common.setEnabled(self.enabled.isChecked())
        self.extended_search.setEnabled(self.enabled.isChecked())
        self.motion.setEnabled(self.enabled.isChecked())
        self.equinox.setEnabled(self.enabled.isChecked())
        self.year.setEnabled(self.enabled.isChecked() and bool(self.equinox.currentData()))

    def _changed(self, *_args):
        self._sync()
        self.changed.emit()

    def state(self) -> options_t:
        return options_t(self.enabled.isChecked(), cast(Literal['fixed', 'refine'], self.motion.currentData()),
                         self.year.value() if self.equinox.currentData() else None,
                         self.enabled.isChecked() and self.export_common.isChecked(), self.extended_search.isChecked())

    def restore(self, options: options_t):
        blockers = [QSignalBlocker(w) for w in (self.enabled, self.motion, self.equinox, self.year, self.export_common, self.extended_search)]
        self.enabled.setChecked(options.enabled)
        self.export_common.setChecked(options.export_common)
        self.extended_search.setChecked(options.extended_search)
        self.motion.setCurrentIndex(self.motion.findData(options.motion))
        self.equinox.setCurrentIndex(self.equinox.findData(options.equinox_jyear is not None))
        self.year.setValue(2000 if options.equinox_jyear is None else options.equinox_jyear)
        self._sync()
        del blockers

    def cleanup(self):
        if self._disposed:
            return
        self._disposed = True
        disconnect(self.enabled, 'toggled', self._changed)
        disconnect(self.extended_search, 'toggled', self._changed)
        disconnect(self.export_common, 'toggled', self._changed)
        disconnect(self.motion, 'currentIndexChanged', self._changed)
        disconnect(self.equinox, 'currentIndexChanged', self._changed)
        disconnect(self.year, 'valueChanged', self._changed)
