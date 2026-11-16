"""Processing checks and a separately selected inspection row."""
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from napari.layers import Image
from qtpy.QtCore import QSignalBlocker, Qt
from qtpy.QtWidgets import QTableWidgetItem

from threei.ui.psf.qt_cleanup import disconnect

from threei.ui.common.layer_types import LAYER_TYPE_FITS_INPUT, LAYER_TYPE_KEY
from threei.ui.psf.source_widgets import source_panel_widgets_t
from threei.ui.psf.frame_state import state_t
from threei.ui.psf.options_display import update as update_options
from threei.ui.psf.task import result_t
from threei.ui.psf.profile_display import stars as display_stars


@dataclass(frozen=True, slots=True)
class row_t:
    status: str = 'Not run'
    stars: str = '—'
    detail: str = ''


def _filter_text(layer: Image) -> str:
    metadata = layer.metadata
    for key in ('band_id', 'filter'):
        value = metadata.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    header = metadata.get('fits_header_summary', {})
    if isinstance(header, dict):
        values = [str(header[key]).strip() for key in ('FILTER',) if header.get(key)]
        if not values:
            values = [str(header[key]).strip() for key in ('FILTER1', 'FILTER2') if header.get(key)]
        if values:
            return ' / '.join(dict.fromkeys(values))
    return '—'


class source_selection_t:
    def __init__(self, viewer, ui: source_panel_widgets_t,
                 on_changed: Callable[[], None], on_input: Callable[[Image], None],
                 target_status: Callable[[Image], tuple[str, str]],
                 frame_state: Callable[[Image], state_t]):
        self.viewer = viewer
        self.ui = ui
        self._on_changed = on_changed
        self._on_input = on_input
        self._target_status = target_status
        self._frame_state = frame_state
        self._layers: list[Image] = []
        self._checked: set[Image] = set()
        self._manual_checks = False
        self._watched: set[Image] = set()
        self._statuses: dict[Image, row_t] = {}
        self._disposed = False
        self.current: Image | None = None
        ui.frames.currentCellChanged.connect(self._selected)
        ui.frames.itemChanged.connect(self._checked_changed)
        ui.select_all.clicked.connect(self.select_all)
        ui.clear.clicked.connect(self.clear_selection)
        viewer.layers.events.inserted.connect(self.refresh)
        viewer.layers.events.removed.connect(self.refresh)

    @property
    def layers(self) -> tuple[Image, ...]:
        return tuple(self._layers)

    @property
    def checked(self) -> tuple[Image, ...]:
        return tuple(layer for layer in self._layers if layer in self._checked)

    @property
    def manual_checks(self) -> bool:
        return self._manual_checks

    def restore(self, checked, current, manual_checks: bool):
        self._checked = set(checked)
        self.current = current
        self._manual_checks = manual_checks
        self._statuses.clear()
        self.refresh()

    def set_status(self, layer: Image, text: str, result: result_t | None = None):
        summary = row_t(text or 'Not run', detail=text)
        if result is not None:
            accepted = sum(star.accepted for star in display_stars(result.estimation))
            summary = row_t('Diagnostics done', f'{accepted}/{len(result.estimation.stars)}',
                            detail=text)
        self._statuses[layer] = summary
        if layer in self._layers:
            blocker = QSignalBlocker(self.ui.frames)
            self._update_row(self._layers.index(layer), layer)
            del blocker

    def _update_row(self, row: int, layer: Image):
        summary = self._statuses.get(layer, row_t())
        target, reason = self._target_status(layer)
        name = Path(str(layer.metadata.get('fits_path', ''))).name or str(layer.name)
        values = ('', name, _filter_text(layer), summary.status, summary.stars, target, '')
        source = f"{layer.metadata.get('fits_path', '')} [HDU {layer.metadata.get('fits_hdu_index', '')}]"
        for column, value in enumerate(values):
            item = self.ui.frames.item(row, column)
            if item is None:
                item = QTableWidgetItem()
                self.ui.frames.setItem(row, column, item)
            item.setText(value)
            item.setToolTip(source+'\nLayer: '+str(layer.name)+'\nFilter: '+_filter_text(layer)+'\n'+summary.detail if column == 1
                            else reason if column == 5 else value if column == 2 else summary.detail)
            if column == 6:
                update_options(item, self._frame_state(layer).settings)
            if column == 0:
                item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                item.setCheckState(Qt.CheckState.Checked if layer in self._checked else Qt.CheckState.Unchecked)

    def refresh_target_statuses(self):
        if self._disposed:
            return
        blocker = QSignalBlocker(self.ui.frames)
        for row, layer in enumerate(self._layers):
            self._update_row(row, layer)
        del blocker

    def _update_count(self):
        self.ui.count.setText(f'Checked {len(self.checked)} of {len(self._layers)} FITS frames.')

    def refresh(self, *_args):
        if self._disposed:
            return
        images = {layer for layer in self.viewer.layers if isinstance(layer, Image)}
        for layer in self._watched-images:
            layer.events.name.disconnect(self.refresh)
            layer.events.metadata.disconnect(self._input_changed)
            layer.events.data.disconnect(self._input_changed)
        for layer in images-self._watched:
            layer.events.name.connect(self.refresh)
            layer.events.metadata.connect(self._input_changed)
            layer.events.data.connect(self._input_changed)
        self._watched = images
        self._layers = [
            layer for layer in self.viewer.layers if isinstance(layer, Image)
            and layer.metadata.get(LAYER_TYPE_KEY) == LAYER_TYPE_FITS_INPUT
            and layer.metadata.get('fits_path') and layer.metadata.get('fits_hdu_index') is not None
        ]
        self._checked.intersection_update(self._layers)
        if not self._manual_checks:
            self._checked.update(self._layers)
        self._statuses = {layer: text for layer, text in self._statuses.items() if layer in self._layers}
        preferred = self.current if self.current in self._layers else self.viewer.layers.selection.active
        self.current = preferred if preferred in self._layers else next(iter(self._layers), None)
        blocker = QSignalBlocker(self.ui.frames)
        scroll = self.ui.frames.verticalScrollBar().value()
        self.ui.frames.setRowCount(len(self._layers))
        for row, layer in enumerate(self._layers):
            self._update_row(row, layer)
        self.ui.frames.setCurrentCell(self._layers.index(self.current) if self.current is not None else -1, 0)
        self.ui.frames.verticalScrollBar().setValue(scroll)
        del blocker
        self._update_count()
        self._on_changed()

    def _input_changed(self, event):
        layer = event.source
        if isinstance(layer, Image):
            self._on_input(layer)
        self.refresh()

    def _selected(self, row: int, _column: int, _previous_row: int, _previous_column: int):
        selected = self._layers[row] if 0 <= row < len(self._layers) else None
        if selected is not self.current:
            self.current = selected
            self._on_changed()

    def _checked_changed(self, item):
        row = item.row()
        if item.column() != 0 or not 0 <= row < len(self._layers):
            return
        self._manual_checks = True
        layer = self._layers[row]
        if item.checkState() == Qt.CheckState.Checked:
            self._checked.add(layer)
        else:
            self._checked.discard(layer)
        self._update_count()
        self._on_changed()

    def select_all(self, *_args):
        self._manual_checks = True
        self._checked = set(self._layers)
        self.refresh()

    def clear_selection(self, *_args):
        self._manual_checks = True
        self._checked.clear()
        self.refresh()

    def cleanup(self):
        if self._disposed:
            return
        self._disposed = True
        disconnect(self.ui.frames, 'currentCellChanged', self._selected)
        disconnect(self.ui.frames, 'itemChanged', self._checked_changed)
        disconnect(self.ui.select_all, 'clicked', self.select_all)
        disconnect(self.ui.clear, 'clicked', self.clear_selection)
        self.viewer.layers.events.inserted.disconnect(self.refresh)
        self.viewer.layers.events.removed.disconnect(self.refresh)
        for layer in self._watched:
            layer.events.name.disconnect(self.refresh)
            layer.events.metadata.disconnect(self._input_changed)
            layer.events.data.disconnect(self._input_changed)
        self._watched.clear()
        self._layers.clear()
        self._checked.clear()
        self._statuses.clear()
        self.current = None
