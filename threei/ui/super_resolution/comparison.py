"""Viewer-owned fixed-centre comparison of persisted PSF results."""
import numpy as np
from qtpy.QtWidgets import QCheckBox, QComboBox, QDialog, QHBoxLayout, QLabel, QPushButton, QTabWidget, QVBoxLayout, QWidget
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg, NavigationToolbar2QT
from matplotlib.figure import Figure
from matplotlib.patches import Circle
from threei.processing.target_superres import SRParams
from threei.processing.sr_regularization import create as regularization_model

from threei.processing.sr_psf_comparison import scene_t, source_t, difference
from threei.processing.sr_psf_diagnostics import decode, radial, apertures


def _regularization_label(layer) -> str:
    spatial = layer.metadata.get('sr_spatial_regularization')
    if spatial:
        return f"λ={spatial['core_lambda']:g}→{spatial['background_lambda']:g}, R={spatial['protected_radius']:g}, W={spatial['transition_width']:g}"
    return f"uniform λ={layer.metadata['sr_psf_regularization']:g}"


def _spatial_map(layer):
    descriptor = layer.metadata.get('sr_spatial_regularization')
    if not descriptor:
        return None
    if descriptor.get('algorithm') != 'target_spatial_gradient_v1':
        raise ValueError('Saved spatial regularization map version is unavailable')
    params = SRParams(mode='single_band_psf', scale=descriptor['scale'], psf_spatial=True,
                      psf_regularization=descriptor['core_lambda'],
                      psf_background_regularization=descriptor['background_lambda'],
                      psf_protected_radius=descriptor['protected_radius'],
                      psf_transition_width=descriptor['transition_width'])
    return regularization_model(params, np.asarray(layer.data).shape, tuple(descriptor['target_yx']))


def _boundaries(axis, layer, colour='cyan'):
    descriptor = layer.metadata.get('sr_spatial_regularization')
    if descriptor:
        cy, cx = descriptor['target_yx']
        for radius in (descriptor['protected_radius'], descriptor['protected_radius']+descriptor['transition_width']):
            axis.add_patch(Circle((cx, cy), radius*descriptor['scale'], fill=False, color=colour, linewidth=1))


def _scene(layer) -> scene_t:
    md = layer.metadata
    payloads = md.get('sr_psf_inputs', [])
    frames = md.get('sr_source_frames', [])
    if len(payloads) != len(frames):
        raise ValueError('Saved comparison source bindings are incomplete')
    sources = tuple(source_t(frame['fits_path'], value['hdu'], tuple(value['source_stamp']), tuple(value['center_yx']))
                    for frame, value in zip(frames, payloads, strict=True))
    return scene_t(np.asarray(layer.data), int(md['sr_scale']), tuple(md['target_center_yx']),
                   md['sr_psf_grid_header'], sources, tuple(decode(value) for value in md['sr_psf_diagnostics']))


class dialog_t(QDialog):
    def __init__(self, viewer):
        super().__init__(viewer.window._qt_window)
        self.setWindowTitle('MFSR comparison — fixed centres')
        self.resize(1100, 800)
        self._viewer = viewer
        self._figures: list[Figure] = []
        self._disposed = False
        self._layers = [layer for layer in viewer.layers if layer.metadata.get('sr_role') == 'hr_image'
                        and layer.metadata.get('sr_psf_diagnostics')]
        column = QVBoxLayout(self)
        row = QHBoxLayout()
        self.first, self.second = QComboBox(), QComboBox()
        for layer in self._layers:
            label = f"{layer.name} ({_regularization_label(layer)})"
            multi = layer.metadata.get('sr_multiband_report')
            if multi:
                label += f" k={multi['components']}, coupling={multi['link']:g}, {layer.metadata['sr_band_variant']}"
            self.first.addItem(label)
            self.second.addItem(label)
        if len(self._layers) > 1:
            self.second.setCurrentIndex(len(self._layers)-1)
        row.addWidget(self.first)
        row.addWidget(self.second)
        self.button = QPushButton('Compare')
        row.addWidget(self.button)
        self.target_view = QCheckBox('Target ±32 native px')
        self.target_view.setChecked(not any(layer.metadata.get('sr_spatial_regularization') for layer in self._layers))
        row.addWidget(self.target_view)
        column.addLayout(row)
        self.status = QLabel('Keep results with spatial regularization on/off for a uniform control. No registration is performed.')
        self.status.setWordWrap(True)
        column.addWidget(self.status)
        self.tabs = QTabWidget()
        column.addWidget(self.tabs)
        self.button.clicked.connect(self._update)
        self.target_view.toggled.connect(self._update)
        self._update()

    def _canvas(self, label: str, rows: int, cols: int):
        figure = Figure(figsize=(10, 6), layout='constrained')
        canvas = FigureCanvasQTAgg(figure)
        self._figures.append(figure)
        page = QWidget()
        column = QVBoxLayout(page)
        column.addWidget(NavigationToolbar2QT(canvas, page))
        column.addWidget(canvas)
        self.tabs.addTab(page, label)
        return figure.subplots(rows, cols, squeeze=False)

    def _update(self, *_args):
        if self._disposed:
            return
        while self.tabs.count():
            page = self.tabs.widget(0)
            self.tabs.removeTab(0)
            page.deleteLater()
        for figure in self._figures:
            figure.clear()
        self._figures.clear()
        if not self._layers:
            self.status.setText('No saved PSF results with forward diagnostics. Run Single-band + PSF or Multi-band first.')
            return
        a, b = self._layers[self.first.currentIndex()], self._layers[self.second.currentIndex()]
        try:
            first, second = _scene(a), _scene(b)
            delta = difference(first, second)
            maps = (_spatial_map(a), _spatial_map(b))
        except (ValueError, KeyError, TypeError) as exc:
            self.status.setText(str(exc))
            return
        low, high = np.percentile(np.r_[first.image.ravel(), second.image.ravel()], [1, 99.5])
        high = max(float(high), float(low)+1e-12)
        axes = self._canvas('Scenes / difference', 1, 3)[0]
        for axis, image, label in zip(axes, (first.image, second.image, delta), (f"A: {_regularization_label(a)}", f"B: {_regularization_label(b)}", 'B − A'), strict=True):
            if label == 'B − A':
                extent = max(float(np.max(np.abs(delta))), 1e-12)
                axis.imshow(image, origin='lower', cmap='RdBu_r', vmin=-extent, vmax=extent)
            else:
                axis.imshow(image, origin='lower', cmap='gray', vmin=low, vmax=high)
            axis.set_title(label)
            if label.startswith('A:'):
                _boundaries(axis, a)
            elif label.startswith('B:'):
                _boundaries(axis, b)
            if self.target_view.isChecked():
                cy, cx = first.target_yx
                radius = 32*first.scale
                axis.set(xlim=(cx-radius, cx+radius), ylim=(cy-radius, cy+radius))
        if any(layer.metadata.get('sr_spatial_regularization') for layer in (a, b)):
            map_axes = self._canvas('Regularization maps', 1, 2)[0]
            for axis, layer, label, model in zip(map_axes, (a, b), ('A', 'B'), maps, strict=True):
                node = np.full(np.asarray(layer.data).shape, layer.metadata['sr_psf_regularization']) if model is None else model.node
                picture = axis.imshow(node, origin='lower', cmap='viridis')
                axis.figure.colorbar(picture, ax=axis, label='Gradient penalty λ')
                _boundaries(axis, layer, 'white')
                axis.set_title(label+': '+_regularization_label(layer))
        profile_axes = self._canvas('Radial profile / apertures', 1, 2)[0]
        for value, label in ((first, 'A'), (second, 'B')):
            radius, profile = radial(value.image, value.target_yx, value.scale)
            profile_axes[0].plot(radius, profile, label=label)
        profile_axes[0].set(xlabel='Radius, native pixels', ylabel='Mean scene intensity')
        for layer, label, colour in ((a, 'A', 'C0'), (b, 'B', 'C1')):
            descriptor = layer.metadata.get('sr_spatial_regularization')
            if descriptor:
                for radius in (descriptor['protected_radius'], descriptor['protected_radius']+descriptor['transition_width']):
                    profile_axes[0].axvline(radius, color=colour, linestyle=':', alpha=.6, label=label+' boundary')
        profile_axes[0].legend()
        values_a = dict(apertures(first.image, first.target_yx, first.scale))
        values_b = dict(apertures(second.image, second.target_yx, second.scale))
        lines = ['Unsubtracted aperture sums / scale² (include sky)',
                 'Radius     A     B     B − A']
        lines += [f'{r:>4}     {v:.8g}     {values_b[r]:.8g}     {values_b[r]-v:+.6g}' for r, v in values_a.items()]
        profile_axes[1].axis('off')
        profile_axes[1].text(0, .95, '\n'.join(lines), va='top', fontfamily='monospace')
        for index, (fa, fb) in enumerate(zip(first.diagnostics, second.diagnostics, strict=True)):
            axes = self._canvas(f'Frame {index+1} residuals', 1, 3)[0]
            valid = fa.weight > 0
            residuals = (np.where(valid, fa.residual, np.nan), np.where(valid, fb.residual, np.nan))
            extent = max(float(np.nanpercentile(np.abs(np.r_[residuals[0][valid], residuals[1][valid]]), 99)), 1e-12)
            for axis, image, label in zip(axes, (*residuals, residuals[1]-residuals[0]), ('A: sqrt(weight) · (data − prediction)', 'B: sqrt(weight) · (data − prediction)', 'B − A residual'), strict=True):
                axis.imshow(image, origin='lower', cmap='RdBu_r', vmin=-extent, vmax=extent)
                axis.set_title(label)
                if self.target_view.isChecked():
                    cy, cx = fa.center_yx[0]-fa.bounds_xy[2], fa.center_yx[1]-fa.bounds_xy[0]
                    axis.set(xlim=(cx-32, cx+32), ylim=(cy-32, cy+32))
            mse_a, mse_b = float(np.mean(fa.residual[valid]**2)), float(np.mean(fb.residual[valid]**2))
            axes[0].set_xlabel(f'{int(valid.sum())} valid samples; MSE {mse_a:.6g}')
            axes[1].set_xlabel(f'MSE {mse_b:.6g}; source Y/X {fa.center_yx[0]:.3f}/{fa.center_yx[1]:.3f}')
        self.status.setText(f'Same sources, centres, grid and observed weights/masks. B − A relative L2: '
                            f'{np.linalg.norm(delta)/max(float(np.linalg.norm(first.image)), 1e-30):.6g}. '
                            'Display clipping only; metrics use all samples. Residual agreement does not certify PSF or comet detail.')
        for figure in self._figures:
            figure.canvas.draw_idle()

    def cleanup(self):
        if self._disposed:
            return
        self._disposed = True
        self.button.clicked.disconnect(self._update)
        self.target_view.toggled.disconnect(self._update)
        for figure in self._figures:
            figure.clear()
        self._figures.clear()
        self._layers.clear()
        self._viewer = None

    def closeEvent(self, event):
        self.cleanup()
        super().closeEvent(event)


class controller_t:
    def __init__(self, viewer, button: QPushButton):
        self._viewer, self._button = viewer, button
        self._dialog: dialog_t | None = None
        self._disposed = False
        button.clicked.connect(self.open)

    def open(self):
        if self._disposed:
            return
        if self._dialog is not None:
            self._dialog.close()
            self._dialog.deleteLater()
        self._dialog = dialog_t(self._viewer)
        self._dialog.show()

    def reset(self):
        if self._dialog is not None:
            self._dialog.close()
            self._dialog.deleteLater()
            self._dialog = None

    def cleanup(self):
        if self._disposed:
            return
        self._disposed = True
        self._button.clicked.disconnect(self.open)
        self.reset()
        self._viewer = None
