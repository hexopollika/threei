"""Disconnect PSF callbacks while Qt may already be deleting child widgets."""
from collections.abc import Callable

from qtpy.compat import isalive
from qtpy.QtCore import QObject


def disconnect(source: QObject, signal_name: str, handler: Callable[..., object]) -> None:
    # Qt disconnects a deleted source itself; touching its Python signal raises.
    if isalive(source):
        getattr(source, signal_name).disconnect(handler)
