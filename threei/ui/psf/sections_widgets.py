"""Source-coordinate section map and descriptive per-section PSF comparisons."""
import numpy as np
from qtpy.QtCore import Qt, QRectF
from qtpy.QtGui import QColor, QImage, QPen, QPixmap, QTransform
from qtpy.QtWidgets import (
    QWidget, QVBoxLayout, QLabel, QTableWidget, QTableWidgetItem,
    QAbstractItemView, QGraphicsScene, QGraphicsView, QGraphicsItem, QTabWidget,
)

from threei.processing.psf_sections import summarize
from threei.ui.psf.task import result_t
from threei.ui.psf.profile_display import stars as display_stars


class section_map_t(QGraphicsView):
    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.fitInView(self.sceneRect(), Qt.AspectRatioMode.KeepAspectRatio)


def _number(value):
    return '—' if value is None else f'{value:.3g}'


def _table(headers, rows):
    table = QTableWidget(len(rows), len(headers))
    table.setHorizontalHeaderLabels(headers)
    table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    for row, values in enumerate(rows):
        for column, value in enumerate(values):
            table.setItem(row, column, QTableWidgetItem(str(value)))
    table.resizeColumnsToContents()
    return table


class sections_panel_widgets_t(QWidget):
    def __init__(self, result: result_t, center_yx: tuple[float, float],
                 roi: tuple[float, float, float, float] | None):
        super().__init__()
        self._selection = None
        self._stars = display_stars(result.estimation)
        layout = QVBoxLayout(self)
        geometry = result.geometry
        if geometry is None:
            layout.addWidget(QLabel('Section geometry unavailable in this result. Rerun diagnostics.'))
            self.report = None
            return
        self.report = summarize(geometry, self._stars, center_yx, result.stamp_radius,
                                comparison_windows=result.estimation.diagnostic_model == 'moffat')
        tabs = QTabWidget()
        layout.addWidget(tabs)
        scene = QGraphicsScene(self)
        height, width = geometry.shape_yx
        scene.setSceneRect(-.5, -.5, width, height)
        if result.overview is not None:
            data = result.overview.pixels
            finite = np.isfinite(data)
            values = data[finite]
            low, high = np.percentile(values, (1, 99.5)) if values.size else (0., 1.)
            gray = np.clip((np.where(finite, data, low)-low)/max(high-low, 1e-12), 0, 1)
            rgb = np.repeat(gray[..., None], 3, axis=-1)
            rgb[result.overview.excluded] = .75*rgb[result.overview.excluded] + .25*np.array([0., 1., 1.])
            pixels = np.ascontiguousarray(rgb*255, dtype=np.uint8)
            image = QImage(pixels.data, pixels.shape[1], pixels.shape[0],
                           pixels.strides[0], QImage.Format.Format_RGB888).copy()
            item = scene.addPixmap(QPixmap.fromImage(image))
            step = max(1, int(np.ceil(max(geometry.shape_yx)/512)))
            item.setTransform(QTransform.fromScale(step, step))
            item.setPos(-.5, -.5)
        pen = QPen(QColor('#00ddff'))
        pen.setCosmetic(True)
        target_sections = []
        center_sections = [str(i+1) for i, section in enumerate(geometry.sections)
                           if section.bounds_xy[0]-.5 <= center_yx[1] < section.bounds_xy[1]-.5
                           and section.bounds_xy[2]-.5 <= center_yx[0] < section.bounds_xy[3]-.5]
        for index, section in enumerate(geometry.sections):
            x0, x1, y0, y1 = section.bounds_xy
            scene.addRect(QRectF(x0-.5, y0-.5, x1-x0, y1-y0), pen)
            label = scene.addSimpleText(f'S{index+1}')
            label.setToolTip(f'Section {index+1}; source HDU {section.source_hdu}')
            label.setBrush(QColor('#00ddff'))
            label.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIgnoresTransformations)
            label.setPos(x0+2, y0+2)
            if roi is not None and roi[0] < x1-.5 and roi[1] > x0-.5 and roi[2] < y1-.5 and roi[3] > y0-.5:
                target_sections.append(str(index+1))
        size = max(width, height)/60
        for star in self._stars:
            x, y = star.candidate_xy
            pen.setColor(QColor('#50ff80' if star.accepted else '#ff982f'))
            scene.addEllipse(x-size/2, y-size/2, size, size, pen)
            if star.shape is not None and star.shape.angle_deg is not None:
                # Fixed-length sticks encode direction only, never physical trail length.
                angle = np.radians(star.shape.angle_deg)
                dx, dy = size*np.cos(angle), size*np.sin(angle)
                scene.addLine(x-dx, y-dy, x+dx, y+dy, pen)
        y, x = center_yx
        pen.setColor(QColor('#ff50ff'))
        scene.addLine(x-2*size, y, x+2*size, y, pen)
        scene.addLine(x, y-2*size, x, y+2*size, pen)
        if roi is not None:
            pen.setColor(QColor('#ffff40'))
            scene.addRect(QRectF(roi[0], roi[2], roi[1]-roi[0], roi[3]-roi[2]), pen)
        pen.setColor(QColor('#ffffff'))
        self._selection = scene.addRect(QRectF(0, 0, 3*size, 3*size), pen)
        self._selection.hide()
        self._selection_size = 3*size
        self.map = section_map_t(scene)
        self.map.setMinimumHeight(240)
        tabs.addTab(self.map, 'Section map')
        rows = []
        nearest = []
        for summary in self.report.sections:
            section = geometry.sections[summary.section]
            rows.append((summary.section+1, section.source_hdu, summary.candidates, summary.accepted,
                         summary.crossing, _number(summary.median_minor), _number(summary.median_major),
                         _number(summary.angle_deg), _number(summary.angle_coherence),
                         _number(summary.median_rms), _number(summary.covariance_scatter)))
            for row in summary.nearest_rows:
                star = self._stars[row]
                shape = star.shape
                nearest.append((summary.section+1, row+1, _number(self.report.distances[row]),
                                _number(shape.fwhm_minor if shape else None),
                                _number(shape.fwhm_major if shape else None),
                                _number(shape.angle_deg if shape else None), _number(star.relative_rms)))
        self.summary = _table(
            ('Section', 'HDU', 'Candidates', 'Accepted inside', 'Boundary/gap',
             'Median minor', 'Median major', 'Axial angle', 'Angle coherence', 'Median RMS', 'Max covariance scatter'), rows)
        tabs.addTab(self.summary, 'By section')
        self.nearest = _table(('Section', 'Profile row', 'Distance to target (px)',
                               'Minor FWHM', 'Major FWHM', 'Angle', 'RMS'), nearest)
        tabs.addTab(self.nearest, 'Nearest profiles')
        caption = QLabel(
            'Cyan: reader sections and exclusion (not Gaia groups). Magenta: target center. '
            + 'Center sections: '+(', '.join(center_sections) or 'uncovered')+'. '
            +
            'Green/orange: accepted/rejected profiles; sticks show orientation only. White: selected profile. '
            + ('Yellow: current MFSR reference ROI; intersected sections: '+(', '.join(target_sections) or 'none')+'. '
               if roi is not None else 'MFSR ROI unavailable: this source is not the current ROI reference. ')
            + 'Nearest: up to five accepted contained profiles per section, with distances; not a local PSF estimate. '
            'Widths in source pixels; angles modulo 180°, coherence 0–1. '
            'Statistics describe accepted contained profiles, not proof of compatible PSFs. '
            'Unknown tracking: widths include stellar motion. Reopen View result after changing MFSR ROI.')
        if result.estimation.diagnostic_model == 'moffat':
            caption.setText(caption.text().replace('Unknown tracking: widths include stellar motion.',
                'Moffat: widths are circular core FWHM before the fitted trail; angles describe the trail. '
                'Gaussian RMS/covariance statistics do not apply and are blank.'))
        caption.setWordWrap(True)
        layout.addWidget(caption)

    def select(self, row: int):
        if self._selection is None:
            return
        self._selection.setVisible(0 <= row < len(self._stars))
        if 0 <= row < len(self._stars):
            x, y = self._stars[row].candidate_xy
            self._selection.setPos(x-self._selection_size/2, y-self._selection_size/2)

    def cleanup(self):
        self._selection = None
        self._stars = ()
