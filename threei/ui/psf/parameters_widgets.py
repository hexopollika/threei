"""Native controls for explicit, per-frame PSF assumptions."""
from dataclasses import dataclass

from qtpy.QtCore import QSignalBlocker
from qtpy.QtCore import Signal  # pyright: ignore[reportPrivateImportUsage]  # QtPy public cross-binding alias.
from qtpy.QtWidgets import QComboBox, QDoubleSpinBox, QFormLayout, QGroupBox, QHBoxLayout, QLabel

from threei.ui.psf.qt_cleanup import disconnect

from threei.processing.frame_data import parameter_origin_t
from threei.processing.psf_models import MAXIMUM_DISPLACEMENT, tracking_t


@dataclass(frozen=True, slots=True)
class parameters_t:
    tracking_known: bool = False
    stars_xy: tuple[float, float] = (0., 0.)
    target_xy: tuple[float, float] = (0., 0.)
    saturation_known: bool = False
    saturation: float = 0.

    def tracking(self) -> tracking_t | None:
        if not self.tracking_known:
            return None
        return tracking_t(self.stars_xy, self.target_xy, parameter_origin_t(
            'manual', 'User-specified full-exposure displacements on the source SCI pixel grid.'))


class psf_parameters_widgets_t(QGroupBox):
    changed = Signal()

    def __init__(self):
        super().__init__('Frame PSF parameters')
        self._disposed = False
        form = QFormLayout(self)
        form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        self.tracking_mode = QComboBox()
        self.tracking_mode.addItems(['Unknown', 'Manual'])
        form.addRow('Tracking', self.tracking_mode)
        self.motion: list[QDoubleSpinBox] = []
        for label in ('Stars ΔX / ΔY', 'Target ΔX / ΔY'):
            row = QHBoxLayout()
            for _ in range(2):
                spin = QDoubleSpinBox()
                spin.setRange(-MAXIMUM_DISPLACEMENT, MAXIMUM_DISPLACEMENT)
                spin.setDecimals(3)
                spin.setSingleStep(.1)
                spin.setSuffix(' px')
                row.addWidget(spin)
                self.motion.append(spin)
            form.addRow(label, row)
        note = QLabel('Displacement over the full exposure on source SCI: +X right, +Y down. '
                      f'Manual zero confirms no motion. Maximum vector length: {MAXIMUM_DISPLACEMENT:g} px. '
                      'The fitting window grows with the supplied displacement.')
        note.setWordWrap(True)
        form.addRow(note)
        self.saturation_mode = QComboBox()
        self.saturation_mode.addItems(['Unknown', 'Manual'])
        form.addRow('Saturation', self.saturation_mode)
        self.saturation = QDoubleSpinBox()
        self.saturation.setRange(-1e12, 1e12)
        self.saturation.setDecimals(6)
        self.saturation.setToolTip('Threshold in the loaded source SCI signal domain, after reader transformations. '
                                   'Do not copy a raw detector limit unless it has the same units and scaling.')
        form.addRow('Source SCI threshold', self.saturation)
        self._controls = [self.tracking_mode, *self.motion, self.saturation_mode, self.saturation]
        self.tracking_mode.currentIndexChanged.connect(self._changed)
        self.saturation_mode.currentIndexChanged.connect(self._changed)
        for spin in (*self.motion, self.saturation):
            spin.valueChanged.connect(self._changed)
        self._enabled()

    def state(self) -> parameters_t:
        return parameters_t(self.tracking_mode.currentIndex() == 1,
                            (self.motion[0].value(), self.motion[1].value()),
                            (self.motion[2].value(), self.motion[3].value()),
                            self.saturation_mode.currentIndex() == 1, self.saturation.value())

    def restore(self, state: parameters_t):
        blockers = [QSignalBlocker(control) for control in self._controls]
        self.tracking_mode.setCurrentIndex(int(state.tracking_known))
        self.saturation_mode.setCurrentIndex(int(state.saturation_known))
        for spin, value in zip(self.motion, state.stars_xy + state.target_xy):
            spin.setValue(value)
        self.saturation.setValue(state.saturation)
        self._enabled()
        del blockers

    def _enabled(self):
        for spin in self.motion:
            spin.setEnabled(self.tracking_mode.currentIndex() == 1)
        self.saturation.setEnabled(self.saturation_mode.currentIndex() == 1)

    def _changed(self, *_args):
        self._enabled()
        self.changed.emit()

    def cleanup(self):
        if self._disposed:
            return
        self._disposed = True
        disconnect(self.tracking_mode, 'currentIndexChanged', self._changed)
        disconnect(self.saturation_mode, 'currentIndexChanged', self._changed)
        for spin in (*self.motion, self.saturation):
            disconnect(spin, 'valueChanged', self._changed)
