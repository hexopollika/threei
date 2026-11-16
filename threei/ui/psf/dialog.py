"""Transient table and pixel previews; numerical fitting stays in the worker."""
import numpy as np
from qtpy.QtCore import Qt
from qtpy.compat import isalive
from qtpy.QtCore import Signal  # pyright: ignore[reportPrivateImportUsage]  # QtPy public cross-binding alias.
from qtpy.QtGui import QImage, QPixmap, QPainter, QPen, QColor
from qtpy.QtWidgets import (
    QAbstractItemView, QComboBox, QDialog, QHBoxLayout, QLabel, QPushButton,
    QTableWidget, QTableWidgetItem, QVBoxLayout, QTabWidget, QWidget, QPlainTextEdit, QGroupBox,
)

from threei.ui.psf.qt_cleanup import disconnect

from threei.ui.psf.assessment_display import columns as assessment_columns, description as assessment_description
from threei.ui.psf.sections_widgets import sections_panel_widgets_t
from threei.processing.psf_models import star_fit_t, diagnostic_model_t, estimation_result_t
from threei.ui.psf.profile_display import stars as display_stars
from threei.processing.psf_catalogue import report_t
from threei.processing.frame_data import sampled_psf_t
from threei.ui.masks.target import exclusion_overview_t
from threei.processing.reconstruction.models import result_t as reconstruction_t
from threei.ui.psf.reconstruction_display import summary as reconstruction_summary, variation, evidence as evidence_text


def _pixmap(data: np.ndarray, limits: tuple[float, float], signed: bool) -> QPixmap:
    low, high = limits
    finite = np.isfinite(data)
    normalized = np.clip((np.where(finite, data, low) - low) / (high-low), 0, 1)
    if signed:
        red = np.minimum(1, 2 * normalized)
        blue = np.minimum(1, 2 * (1-normalized))
        green = np.minimum(red, blue)
        rgb = np.stack([red, green, blue], axis=-1)
    else:
        rgb = np.repeat(normalized[..., None], 3, axis=-1)
    rgb[~finite] = (1, 0, 1)
    pixels = np.ascontiguousarray(np.round(rgb * 255), dtype=np.uint8)
    image = QImage(pixels.data, pixels.shape[1], pixels.shape[0],
                   pixels.strides[0], QImage.Format.Format_RGB888).copy()
    return QPixmap.fromImage(image).scaled(192, 192, Qt.AspectRatioMode.KeepAspectRatio,
                                           Qt.TransformationMode.FastTransformation)


def _overview_pixmap(overview: exclusion_overview_t) -> QPixmap:
    data = overview.pixels
    finite = np.isfinite(data)
    values = data[finite]
    low, high = np.percentile(values, [1, 99.5]) if values.size else (0., 1.)
    high = max(float(high), float(low)+1e-12)
    gray = np.clip((np.where(finite, data, low)-low)/(high-low), 0, 1)
    rgb = np.repeat(gray[..., None], 3, axis=-1)
    mask = overview.excluded
    rgb[mask] = .8*rgb[mask] + .2*np.array([0., 1., 1.])
    padded = np.pad(mask, 1)
    inner = (padded[:-2, 1:-1] & padded[2:, 1:-1]
             & padded[1:-1, :-2] & padded[1:-1, 2:])
    rgb[mask & ~inner] = (0, 1, 1)
    rgb[~finite] = (1, 0, 1)
    pixels = np.ascontiguousarray(np.round(rgb*255), dtype=np.uint8)
    image = QImage(pixels.data, pixels.shape[1], pixels.shape[0],
                   pixels.strides[0], QImage.Format.Format_RGB888).copy()
    return QPixmap.fromImage(image).scaled(320, 200, Qt.AspectRatioMode.KeepAspectRatio,
                                           Qt.TransformationMode.FastTransformation)


class psf_diagnostics_dialog_t(QDialog):
    selection_changed = Signal(int)

    def _add_reconstruction(self, layout: QVBoxLayout, result: reconstruction_t, stars: tuple[star_fit_t, ...]):
        status = QLabel(reconstruction_summary(result))
        status.setWordWrap(True)
        layout.addWidget(status)
        evidence_group = QGroupBox('PSF evidence')
        evidence_layout = QVBoxLayout(evidence_group)
        evidence_label = QLabel(evidence_text(result, stars))
        evidence_label.setTextFormat(Qt.TextFormat.PlainText)
        evidence_label.setWordWrap(True)
        evidence_layout.addWidget(evidence_label)
        layout.addWidget(evidence_group)
        variation_group = QGroupBox('Kernel variation')
        variation_layout = QVBoxLayout(variation_group)
        variation_label = QLabel(variation(result))
        variation_label.setTextFormat(Qt.TextFormat.PlainText)
        variation_label.setWordWrap(True)
        variation_layout.addWidget(variation_label)
        layout.addWidget(variation_group)
        tabs = QTabWidget()
        evidence = QPlainTextEdit('\n'.join(result.notes))
        evidence.setReadOnly(True)
        tabs.addTab(evidence, 'Reconstruction evidence')
        if result.common is not None:
            page = QWidget()
            column = QVBoxLayout(page)
            image = QLabel()
            image.setPixmap(_pixmap(result.common.kernel, (0., float(result.common.kernel.max())), False))
            column.addWidget(image)
            from threei.processing.reconstruction.target import assessment
            description = QLabel(assessment(result)+'\nTraining IDs: '+', '.join(result.common.fit.training))
            description.setWordWrap(True)
            column.addWidget(description)
            tabs.addTab(page, 'Full common / target')
        for fold in result.folds:
            page = QWidget()
            column = QVBoxLayout(page)
            row = QHBoxLayout()
            image = QLabel()
            image.setPixmap(_pixmap(fold.stationary, (0., float(fold.stationary.max())), False))
            row.addWidget(image)
            nominal = 0. if result.motion is None else float(np.hypot(*result.motion.stars_xy))
            nominal_angle = 0. if result.motion is None else float(np.arctan2(result.motion.stars_xy[1], result.motion.stars_xy[0]) % np.pi)
            angle_delta = float(np.degrees((fold.fit.angle-nominal_angle+np.pi/2) % np.pi-np.pi/2))
            text = QLabel(f'Stationary PSF, native pixels; finite-aperture sum {fold.stationary.sum():.6g}.\n'
                          f'Training anchors: {len(fold.fit.training)}; numerical fit: {"valid" if fold.fit.valid else "FAILED"}.\n'
                          f'Trail {fold.fit.length:.4f} px (nominal {nominal:.4f}); angle {np.degrees(fold.fit.angle):.4f}° '
                          f'(correction {angle_delta:+.4f}°).\n'
                          'Heldout stars fit only sky, flux and centre. Residual checks are experimental.\n'
                          'Training IDs: '+', '.join(fold.fit.training))
            text.setWordWrap(True)
            row.addWidget(text, 1)
            column.addLayout(row)
            table = QTableWidget(len(fold.validation), 6)
            table.setHorizontalHeaderLabels(['Heldout ID', 'Section', 'Check', 'Peak |res/σ|', 'χ²/dof', 'Core MSE'])
            table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
            for i, value in enumerate(fold.validation):
                for j, cell in enumerate((value.source_id, f'S{value.section+1}', 'Pass' if value.passed else 'FAIL',
                                          f'{value.peak:.4f}', f'{value.reduced_chi2:.4f}', f'{value.core_mse:.4f}')):
                    table.setItem(i, j, QTableWidgetItem(cell))
            table.resizeColumnsToContents()
            column.addWidget(table)
            name = 'Common' if fold.section is None else f'S{fold.section+1}'
            tabs.addTab(page, f'{name} / fold {fold.fold+1}')
        tabs.setMinimumHeight(280)
        if result.folds:
            tabs.setCurrentIndex(1)
        layout.addWidget(tabs)

    def __init__(self, parent, title: str, description: str, stars: tuple[star_fit_t, ...],
                 overview: exclusion_overview_t | None = None, psf: sampled_psf_t | None = None,
                 matching: report_t | None = None, sections: sections_panel_widgets_t | None = None,
                 diagnostic_model: diagnostic_model_t = 'gaussian', reconstruction: reconstruction_t | None = None,
                 target_status: str = 'Target PSF unavailable'):
        super().__init__(parent)
        self._stars: tuple[star_fit_t, ...] = stars
        self._disposed = False
        self.sections = sections
        self.setWindowTitle(title)
        outer_layout = QVBoxLayout(self)
        if reconstruction is None:
            layout = outer_layout
        else:
            pages = QTabWidget()
            profiles_page = QWidget()
            layout = QVBoxLayout(profiles_page)
            pages.addTab(profiles_page, 'Stellar profiles')
            reconstruction_page = QWidget()
            self._add_reconstruction(QVBoxLayout(reconstruction_page), reconstruction, stars)
            pages.addTab(reconstruction_page, 'Reconstruction')
            pages.setCurrentIndex(1)
            outer_layout.addWidget(pages)
        note = QLabel(description)
        note.setWordWrap(True)
        header = QHBoxLayout()
        header.addWidget(note, 1)
        self.overview = QLabel('Exclusion overview unavailable')
        self.overview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        if overview is not None:
            column = QVBoxLayout()
            self.overview.setPixmap(_overview_pixmap(overview))
            column.addWidget(self.overview)
            caption = QLabel(overview.summary)
            caption.setWordWrap(True)
            caption.setMaximumWidth(330)
            column.addWidget(caption)
            header.addLayout(column)
        layout.addLayout(header)
        kernel_row = QHBoxLayout()
        self.kernel_image = QLabel(target_status)
        self.kernel_image.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.kernel_summary = QLabel('')
        self.kernel_summary.setWordWrap(True)
        if psf is not None:
            kernel = psf.kernel
            self.kernel_image.setPixmap(_pixmap(kernel, (0., float(kernel.max())), False))
            self.kernel_summary.setText(
                f'Experimental target PSF: {kernel.shape[1]} × {kernel.shape[0]} input pixels; '
                f'sum={kernel.sum():.6g}. Linear display: black 0, white peak.\n'
                + psf.origin.description + '\n' + psf.assessment)
        kernel_row.addWidget(self.kernel_image)
        kernel_row.addWidget(self.kernel_summary, 1)
        layout.addLayout(kernel_row)
        headers = [
            'X (px, 0-based)', 'Y (px, 0-based)', 'Profile check', 'Relative RMS',
            'SNR', 'FWHM minor (px)', 'FWHM major (px)', 'Angle (deg)',
        ]
        if diagnostic_model == 'moffat':
            headers[3:8] = ['χ²/dof', 'Flux/error', 'Core FWHM (px)', 'Trail length (px)', 'Trail angle (deg)']
        if sections is not None and sections.report is not None:
            headers += ['Sections', 'Stamp contained', 'Target distance (px)']
        if matching is not None:
            headers += ['Gaia source ID', 'Match residual (px)', 'Geometry group']
        headers += ['Moffat fit', 'Moffat shape check'] if diagnostic_model == 'moffat' else ['Gaussian trail fit', 'Gaussian trail shape check']
        if diagnostic_model == 'moffat':
            headers[3:3] = ['Window (px)', 'Stability', 'Surroundings']
        self.table = QTableWidget(len(stars), len(headers))
        self.table.setHorizontalHeaderLabels(headers)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setToolTip('Gaussian component FWHM. Angle from +X toward +Y in the input array, modulo 180; not a sky position angle. Nearly circular: angle undefined.')
        if diagnostic_model == 'moffat':
            self.table.setToolTip('Moffat core FWHM before the fitted trail; angle from +X toward +Y, modulo 180. '
                                 'Flux/error is conditional on the fitted model. Accepted is a descriptive check, not target PSF availability.')
        displayed = display_stars(estimation_result_t(stars, psf, (), diagnostic_model))
        for row, star in enumerate(displayed):
            shape = star.shape
            values = [f'{star.candidate_xy[0]:.1f}', f'{star.candidate_xy[1]:.1f}', star.reason,
                      '' if star.relative_rms is None else f'{star.relative_rms:.4f}',
                      '' if star.snr is None else f'{star.snr:.1f}',
                      '' if shape is None else f'{shape.fwhm_minor:.3f}',
                      '' if shape is None else f'{shape.fwhm_major:.3f}',
                      '' if shape is None or shape.angle_deg is None else f'{shape.angle_deg:.1f}']
            if sections is not None and sections.report is not None:
                member = sections.report.membership[row]
                values += [', '.join(str(i+1) for i in member.sections) or 'uncovered',
                           'Yes' if member.contained else 'No',
                           f'{sections.report.distances[row]:.1f}']
            if matching is not None:
                match = matching.matches[row]
                values += [match.source_id, f'{match.residual_px:.3f}', str(match.group_index+1)]
            comparison = star.trail_diagnostics
            trail = (comparison.moffat if diagnostic_model == 'moffat' else comparison.trail) if comparison is not None else None
            if diagnostic_model == 'moffat':
                values[3] = '' if trail is None else f'{trail.reduced_chi2:.3f}'
                values[6] = '' if trail is None else f'{trail.extent_px:.2f}'
            values += [trail.numerical_status if trail is not None else
                       comparison.reason if comparison is not None else 'Not calculated',
                       trail.shape_status if trail is not None else '']
            if diagnostic_model == 'moffat':
                values[3:3] = assessment_columns(comparison)
            for column, value in enumerate(values):
                self.table.setItem(row, column, QTableWidgetItem(value))
        self.table.resizeColumnsToContents()
        if sections is None:
            layout.addWidget(self.table, 1)
        else:
            tabs = QTabWidget()
            tabs.addTab(self.table, 'Profiles')
            tabs.addTab(sections, 'Sections')
            layout.addWidget(tabs, 1)
            self.selection_changed.connect(sections.select)
        self.detail = QLabel('Select a candidate to inspect its pixels. No candidates.' if not stars else '')
        self.detail.setWordWrap(True)
        layout.addWidget(self.detail)
        self.profile_model = QComboBox()
        for label, key in (('Moffat + trail', 'moffat'), ('Gaussian (legacy)', 'original'),
                           ('Gaussian + trail', 'trail'), ('Comparison Gaussian', 'gaussian')):
            self.profile_model.addItem(label, key)
        if diagnostic_model == 'moffat':
            self.profile_model.addItem('Surroundings 97', 'surroundings')
        self.profile_model.setCurrentIndex(self.profile_model.findData('moffat' if diagnostic_model == 'moffat' else 'original'))
        self.profile_model.setToolTip('Comparison models use the same selected pixels and planar background. '
                                     'Original Gaussian uses its own fitting window and acceptance rules. '
                                     'Preview selection does not change the primary model, table checks or source markers.')
        layout.addWidget(QLabel('Preview model'))
        layout.addWidget(self.profile_model)
        previews = QHBoxLayout()
        self.images: list[QLabel] = []
        self.captions: list[QLabel] = []
        for caption_text in ('Source', 'Gaussian model + background', 'Residual: source − model'):
            column = QVBoxLayout()
            caption = QLabel(caption_text)
            self.captions.append(caption)
            caption.setAlignment(Qt.AlignmentFlag.AlignCenter)
            column.addWidget(caption)
            image = QLabel('Unavailable')
            image.setAlignment(Qt.AlignmentFlag.AlignCenter)
            image.setMinimumSize(192, 192)
            self.images.append(image)
            column.addWidget(image)
            previews.addLayout(column)
        layout.addLayout(previews)
        self.scale = QLabel('')
        self.scale.setWordWrap(True)
        layout.addWidget(self.scale)
        close = QPushButton('Close')
        close.clicked.connect(self.close)
        outer_layout.addWidget(close)
        self.table.currentCellChanged.connect(self._select)
        self.profile_model.currentIndexChanged.connect(self._model_changed)
        if stars:
            self.table.setCurrentCell(0, 0)
        self.resize(1050, 850)

    def _select(self, row, *_args):
        if self._disposed or not 0 <= row < len(self._stars):
            return
        self.selection_changed.emit(row)
        star = self._stars[row]
        self.detail.setText(f'Candidate X={star.candidate_xy[0]:g}, Y={star.candidate_xy[1]:g}: '
                           f'{star.reason}. Image orientation: +X right, +Y down. '
                           'Widths describe the Gaussian fit, not a calibrated target PSF.')
        for image in self.images:
            image.clear()
            image.setText('Unavailable')
        self.scale.clear()
        preview = star.preview
        self.captions[1].setText('Gaussian model + background')
        kind = self.profile_model.currentData()
        if kind == 'surroundings':
            self._show_surroundings(star)
            return
        self.captions[0].setText('Source')
        self.captions[2].setText('Residual: source − model')
        if kind != 'original':
            comparison = star.trail_diagnostics
            trail_selected = kind != 'gaussian'
            fitted = None if comparison is None else getattr(comparison, kind)
            self.captions[1].setText(self.profile_model.currentText() + ' + background')
            if fitted is None:
                self.detail.setText('Selected model not calculated; run PSF diagnostics again.' if comparison is None or comparison.trail is not None
                                    else comparison.reason)
                return
            preview = fitted.preview
            extent_name = 'Trail length' if trail_selected else 'Major sigma'
            significance = 'unavailable' if fitted.flux_snr is None else f'{fitted.flux_snr:.1f}'
            delta = '' if comparison.delta_bic is None else f' ΔBIC (Gaussian − trail)={comparison.delta_bic:.1f}.'
            width = f'core sigma={fitted.core_sigma_px:.2f} px'
            support_note = 'full four-sigma support'
            if kind == 'moffat' and fitted.beta is not None:
                gamma = fitted.core_sigma_px*np.sqrt(2*fitted.beta)
                fwhm = 2*gamma*np.sqrt(np.expm1(np.log(2)/fitted.beta))
                error = '' if fitted.beta_error is None else f' ±{fitted.beta_error:.2g} (conditional)'
                aperture = '' if fitted.aperture_fraction is None else f'; fitted flux inside window={100*fitted.aperture_fraction:.2f}%'
                width = f'core FWHM={fwhm:.2f} px; gamma={gamma:.2f} px; beta={fitted.beta:.2f}{error}{aperture}'
                support_note = '≥99% model flux in window (Moffat has extended wings)'
                delta = '' if comparison.moffat_delta_bic is None else f' ΔBIC (Gaussian trail − Moffat trail)={comparison.moffat_delta_bic:.1f}.'
            self.detail.setText(
                f'Fit: {fitted.numerical_status}; shape: {fitted.shape_status}. '
                f'{extent_name}={fitted.extent_px:.2f} px; {width}; '
                f'angle={fitted.angle_deg:.1f}° (+X toward +Y, modulo 180). '
                f'Conditional flux/error={significance}; χ²/dof={fitted.reduced_chi2:.3f}.{delta}\n'
                f'Noise: {comparison.noise_source}. Shape checks: flux/error ≥20, χ²/dof ≤2, '
                f'maximum |residual/σ| ≤8, {support_note}. These are descriptive checks. '
                'Close blends can mimic a trail; angle is unreliable for a short or weak trail. '
                'Target PSF eligibility: not established by this comparison; no target kernel is generated.')
        if kind == 'moffat':
            self.detail.setText(self.detail.text()+'\n'+assessment_description(star.trail_diagnostics))
        if preview is None or preview.science.size == 0:
            return
        arrays = (preview.science, preview.model)
        finite = [array[np.isfinite(array)] for array in arrays if array is not None]
        values = np.concatenate(finite)
        if values.size == 0:
            self.scale.setText('No finite pixels available.')
            return
        low, high = float(values.min()), float(values.max())
        if high <= low:
            high = low + max(1.0, abs(low) * 1e-6)
        for image, data in zip(self.images[:2], arrays):
            if data is not None:
                image.setPixmap(_pixmap(data, (low, high), False))
        scale = f'Source/model share linear range [{low:.5g}, {high:.5g}] in source signal units.'
        if preview.residual is not None:
            finite_residual = preview.residual[np.isfinite(preview.residual)]
            if finite_residual.size:
                limit = float(np.max(np.abs(finite_residual)))
                display_limit = limit if limit > 0 else 1.0
                self.images[2].setPixmap(_pixmap(preview.residual, (-display_limit, display_limit), True))
                scale += f' Residual: ±{limit:.5g}; blue negative, white zero, red positive.'
        else:
            scale += ' No usable fitted model for this candidate.'
        self.scale.setText(scale + ' Nonfinite pixels: magenta.')

    def _show_surroundings(self, star: star_fit_t):
        comparison = star.trail_diagnostics
        self.detail.setText(assessment_description(comparison))
        assessment = None if comparison is None else comparison.assessment
        surroundings = None if assessment is None else assessment.surroundings
        self.captions[0].setText('Native section context 97×97')
        self.captions[1].setText('Predictive residual (σ)')
        self.captions[2].setText('Window outlines')
        self.images[2].setText('Cyan: fitting window\nYellow: verification 41\nMagenta: unavailable')
        if surroundings is None or comparison is None:
            return
        science = np.where(surroundings.valid, surroundings.science, np.nan)
        values = science[surroundings.valid]
        low, high = np.percentile(values, (1, 99.5))
        high = max(float(high), float(low)+1e-12)
        residual = np.where(surroundings.valid, surroundings.normalized_residual, np.nan)
        for label, data, limits, signed in (
                (self.images[0], science, (float(low), high), False),
                (self.images[1], residual, (-8., 8.), True)):
            pixmap = _pixmap(data, limits, signed)
            painter = QPainter(pixmap)
            for radius, color in ((comparison.radius, '#00ffff'), (20, '#ffff00')):
                if radius == 20 and comparison.radius == 20:
                    continue
                painter.setPen(QPen(QColor(color), 1))
                scale = pixmap.width()/97
                left = round((48-radius)*scale)
                size = round((2*radius+1)*scale)
                painter.drawRect(left, left, size, size)
            painter.end()
            label.setPixmap(pixmap)
        self.scale.setText('Source: 1–99.5 percentile display only. Predictive residual: fixed ±8σ; '
                           'blue negative, red positive. No 97px refit; unavailable pixels are excluded.')

    def _model_changed(self, *_args):
        self._select(self.table.currentRow())

    def cleanup(self):
        if self._disposed:
            return
        self._disposed = True
        if self.sections is not None:
            self.sections.cleanup()
        if isalive(self):
            self.selection_changed.emit(-1)
        disconnect(self.table, 'currentCellChanged', self._select)
        disconnect(self.profile_model, 'currentIndexChanged', self._model_changed)
        self._stars = ()
        if isalive(self.kernel_image):
            self.kernel_image.clear()

    def done(self, result):
        self.cleanup()
        super().done(result)

    def closeEvent(self, event):
        self.cleanup()
        super().closeEvent(event)
