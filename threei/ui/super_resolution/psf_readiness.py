"""Presentation of PSF availability; never assigns kernels to the solver."""
from collections.abc import Callable

from napari.layers import Image
from qtpy.QtCore import QSignalBlocker, Qt, QTimer
from qtpy.QtWidgets import QLabel, QListWidget

from threei.ui.psf.readiness import readiness_t


class psf_readiness_controller_t:
    def __init__(self, viewer, frames: QListWidget, detail: QLabel):
        self._viewer = viewer
        self._frames = frames
        self._detail = detail
        self._provider: Callable[[Image], readiness_t] | None = None
        self._disposed = False
        self._timer = QTimer(frames)
        self._timer.setInterval(1000)
        self._timer.timeout.connect(self.refresh)
        frames.currentRowChanged.connect(self.refresh)

    def bind(self, provider: Callable[[Image], readiness_t]):
        self._provider = provider
        self._timer.start()
        self.refresh()

    def refresh(self, *_args):
        if self._disposed:
            return
        layers = {str(id(layer)): layer for layer in self._viewer.layers if isinstance(layer, Image)}
        detail = 'Select a frame to inspect target PSF availability.'
        blocker = QSignalBlocker(self._frames)
        for row in range(self._frames.count()):
            item = self._frames.item(row)
            layer = layers.get(str(item.data(Qt.ItemDataRole.UserRole)))
            if layer is None:
                continue
            value = (self._provider(layer) if self._provider else
                     readiness_t('Missing', 'PSF diagnostics panel is not connected.'))
            text = f'{layer.name} — PSF: {value.status}'
            source = f"{layer.metadata.get('fits_path', '')} [HDU {layer.metadata.get('fits_hdu_index', '')}]"
            reason = f'{layer.name}: {value.status}\n{source}\n{value.reason}'
            if item.text() != text:
                item.setText(text)
            if item.toolTip() != reason:
                item.setToolTip(reason)
            if row == self._frames.currentRow():
                detail = reason
        del blocker
        detail += '\nClassic/Single-band do not use PSF kernels. Single-band + PSF and Multi-band require a current kernel for every input. Selecting a saved result reuses its recipe kernels; select source layers to use new diagnostics.'
        if self._detail.text() != detail:
            self._detail.setText(detail)

    def cleanup(self):
        if self._disposed:
            return
        self._disposed = True
        self._timer.stop()
        self._timer.timeout.disconnect(self.refresh)
        self._frames.currentRowChanged.disconnect(self.refresh)
        self._provider = None
