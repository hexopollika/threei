"""Native widgets for the standalone PSF panel."""
from qtpy.QtWidgets import (
    QFormLayout, QCheckBox, QGroupBox, QLabel, QPushButton, QSpinBox, QComboBox,
    QWidget, QVBoxLayout,
)

from threei.processing.stellar_runtime import capacity
from threei.ui.psf.source_widgets import source_panel_widgets_t
from threei.ui.psf.parameters_widgets import psf_parameters_widgets_t
from threei.ui.psf.catalogue_widgets import catalogue_panel_widgets_t
from threei.ui.psf.reconstruction_widgets import reconstruction_widgets_t


class psf_diagnostics_panel_widgets_t:
    def __init__(self):
        self.panel = QWidget()
        layout = QVBoxLayout(self.panel)
        self.sources = source_panel_widgets_t()
        layout.addWidget(self.sources)
        self.catalogue = catalogue_panel_widgets_t()
        computation = QGroupBox('Calculate checked frames')
        computation_form = QFormLayout(computation)
        self.workers = QComboBox()
        self.workers.addItem('Auto (CPU − 1)', None)
        for limit in range(1, capacity()+1):
            self.workers.addItem(str(limit), limit)
        self.workers.setToolTip('Auto: system logical CPU count minus one, minimum one. '
                                'Maximum concurrent stellar/profile model fits for the checked-frame queue. '
                                'Frames remain sequential; BLAS uses one thread. Limited by available CPUs '
                                'and tasks. Changing this does not invalidate PSF results. '
                                'This execution setting is not stored in sessions.')
        computation_form.addRow('PSF workers', self.workers)
        layout.addWidget(computation)
        self.button = QPushButton('Calculate checked frames — 0')
        self.button.setToolTip('Process checked FITS frames sequentially with their individual settings. Uses source ERR/DQ and target exclusion; enabled image masks are optional; display filters are not used.')
        computation_form.addRow(self.button)
        self.batch_status = QLabel('')
        self.batch_status.setWordWrap(True)
        computation_form.addRow(self.batch_status)
        self.group = QGroupBox('Settings for selected frame')
        layout.addWidget(self.group)
        form = QFormLayout(self.group)
        form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        self.current_frame = QLabel('No frame selected')
        self.current_frame.setWordWrap(True)
        self.current_frame.setStyleSheet('font-weight: bold;')
        form.addRow(self.current_frame)
        scope = QLabel('Changes apply only to the frame named above.')
        scope.setWordWrap(True)
        form.addRow(scope)
        self.model = QComboBox()
        self.model.addItem('Moffat + trail', 'moffat')
        self.model.addItem('Gaussian (legacy)', 'gaussian')
        self.model.setToolTip('Moffat is the default stellar diagnostic. No silent fallback on failure. '
                              'Legacy Gaussian retains its separate experimental target-kernel checks.')
        form.addRow('Model', self.model)
        self.use_image_masks = QCheckBox()
        self.use_image_masks.setChecked(True)
        self.use_image_masks.setToolTip('Exclude enabled masks of this source frame from detection, registration and PSF profiles.')
        form.addRow('Use image masks', self.use_image_masks)
        self.reconstruction = reconstruction_widgets_t()
        form.addRow(self.reconstruction)
        self.window = QComboBox()
        self.window.addItem('Fixed 65', 'fixed65')
        self.window.addItem('Auto', 'auto')
        self.window.setToolTip('Moffat: choose the largest admissible 41/49/57/65 pixel window before fitting. '
                               'Fit failures never trigger a smaller-window retry. Stability and surroundings are informational.')
        form.addRow('Window', self.window)
        self.candidates = QComboBox()
        self.candidates.addItem('Image peaks', 'peaks')
        self.candidates.addItem('Gaia catalogue', 'gaia')
        self.candidates.setCurrentIndex(self.candidates.findData('gaia'))
        form.addRow('Candidates', self.candidates)
        form.addRow(self.catalogue.group)
        self.mode = QComboBox()
        self.mode.addItem('Auto', 'auto')
        self.mode.addItem('Manual radius', 'manual')
        form.addRow('Target exclusion', self.mode)
        display = QGroupBox('Display')
        display_form = QFormLayout(display)
        layout.addWidget(display)
        self.show_exclusion = QCheckBox('Show exclusion')
        self.show_exclusion.setChecked(True)
        self.show_exclusion.setToolTip('Show the last successful exclusion on the reference image. This does not change PSF measurements.')
        display_form.addRow(self.show_exclusion)
        self.show_stars = QCheckBox('Show stars')
        self.show_stars.setChecked(True)
        self.show_stars.setToolTip('Show fitted candidates and available section boundaries on the source image; this does not rerun diagnostics. In Image peaks mode, candidates are not catalogue identifications.')
        display_form.addRow(self.show_stars)
        legend = QLabel('Green circle: accepted profile. Orange cross: rejected. Yellow square: selected row. Cyan lines: reader sections.')
        legend.setWordWrap(True)
        display_form.addRow(legend)
        self.radius = QSpinBox()
        self.radius.setEnabled(False)
        self.radius.setRange(16, 100000)
        self.radius.setValue(256)
        self.radius.setToolTip('Exclude this radius around the Core Search target center, in source pixels.')
        form.addRow('Manual radius (px)', self.radius)
        self.parameters = psf_parameters_widgets_t()
        form.addRow(self.parameters)
        self.view_result = QPushButton('View result')
        self.view_result.setEnabled(False)
        form.addRow(self.sources.psf_group)
        form.addRow(self.sources.evidence_group)
        form.addRow(self.sources.kernel_variation_group)
        form.addRow(self.view_result)
        form.addRow(self.sources.detail)
        self.status = QLabel('Reference FITS; set target center with Core Search.')
        self.status.setWordWrap(True)
        form.addRow(self.status)

        layout.addStretch(1)
