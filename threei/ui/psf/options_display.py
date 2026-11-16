"""Read-only per-frame option badges; settings remain owned by the controller."""
from qtpy.QtCore import Qt, QRect
from qtpy.QtGui import QColor, QPen
from qtpy.QtWidgets import QApplication, QStyle, QStyledItemDelegate, QStyleOptionViewItem

from threei.ui.psf.frame_state import settings_t


def update(item, settings: settings_t) -> None:
    options = settings.reconstruction
    applicable = settings.diagnostic_model == 'moffat'
    enabled = applicable and options.enabled
    choices = (options.enabled, options.export_common, options.extended_search)
    active = (enabled, enabled and options.export_common, enabled and options.extended_search)
    states = tuple(1 if used else 2 if selected else 0 for selected, used in zip(choices, active))
    names = ('R: Enable reconstruction', 'C: Use full common PSF for MFSR', 'E: Extended PSF search')
    lines = []
    for name, state in zip(names, states):
        status = 'On' if state == 1 else 'Off'
        if state == 2:
            reason = 'requires Moffat model' if not applicable else 'reconstruction is off'
            status = 'Selected, inactive: '+reason
        lines.append(name+' — '+status)
    lines.append('Settings only. Actual kernel availability is shown in MFSR PSF.')
    text = '\n'.join(lines)
    item.setText('R C E')
    item.setData(Qt.ItemDataRole.UserRole, states)
    item.setData(Qt.ItemDataRole.AccessibleTextRole, text)
    item.setToolTip(text)


class options_delegate_t(QStyledItemDelegate):
    """Paint three fixed-position badges without intercepting row selection."""

    def paint(self, painter, option, index):
        styled = QStyleOptionViewItem(option)
        self.initStyleOption(styled, index)
        styled.text = ''
        style = styled.widget.style() if styled.widget is not None else QApplication.style()
        style.drawControl(QStyle.ControlElement.CE_ItemViewItem, styled, painter, styled.widget)
        states = index.data(Qt.ItemDataRole.UserRole)
        if states is None:
            return
        painter.save()
        painter.setRenderHint(painter.RenderHint.Antialiasing)
        width, gap, height = 22, 3, min(22, option.rect.height()-6)
        left = option.rect.center().x()-(3*width+2*gap)//2
        for position, (letter, color, state) in enumerate(zip(
                ('R', 'C', 'E'), ('#68a9ed', '#4fc7bc', '#bd93e5'), states)):
            rect = QRect(left+position*(width+gap), option.rect.center().y()-height//2, width, height)
            edge = QColor(color) if state == 1 else option.palette.mid().color()
            pen = QPen(edge)
            if state == 2:
                pen.setStyle(Qt.PenStyle.DashLine)
            painter.setPen(pen)
            painter.setBrush(QColor(color) if state == 1 else option.palette.window().color())
            painter.drawRoundedRect(rect, 3, 3)
            painter.setPen(QColor('#142332') if state == 1 else option.palette.text().color())
            painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, letter)
        painter.restore()
