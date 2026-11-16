"""Thread-safe progress and cancellation at long-running operation boundaries."""

from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from threading import Lock


class operation_cancelled_t(Exception):
    """Cooperative cancellation; the caller still owns resource cleanup."""


@dataclass(frozen=True)
class progress_t:
    stage: str = "Preparing…"
    completed: int = 0
    total: int = 0
    cancellable: bool = True
    unit: str = "bytes"


class operation_control_t:
    def __init__(self):
        self._lock = Lock()
        self._cancelled = False
        self._progress = progress_t()

    @property
    def progress(self) -> progress_t:
        with self._lock:
            return self._progress

    @property
    def cancelled(self) -> bool:
        with self._lock:
            return self._cancelled

    def cancel(self) -> bool:
        with self._lock:
            if not self._progress.cancellable:
                return False
            self._cancelled = True
            return True

    def check(self) -> None:
        with self._lock:
            if self._cancelled:
                raise operation_cancelled_t()

    def report(self, stage: str, completed: int = 0, total: int = 0, unit: str = "bytes") -> None:
        with self._lock:
            if self._cancelled:
                raise operation_cancelled_t()
            self._progress = progress_t(stage, completed, total, unit=unit)

    def begin_recovery(self, stage: str) -> None:
        """Recovery must finish even when the original operation was cancelled."""
        with self._lock:
            self._progress = progress_t(stage, cancellable=False)

    def begin_commit(self) -> None:
        # Cancellation and the irreversible replacement have a single ordering point.
        with self._lock:
            if self._cancelled:
                raise operation_cancelled_t()
            self._progress = progress_t("Finishing save…", cancellable=False)


_current: ContextVar[operation_control_t | None] = ContextVar("operation", default=None)


@contextmanager
def scope(control: operation_control_t):
    """Bind progress only to this worker; numerical callers need no UI dependency."""
    token = _current.set(control)
    try:
        control.check()
        yield
        control.check()
    finally:
        _current.reset(token)


def checkpoint(stage: str | None = None, completed: int = 0, total: int = 0, unit: str = "steps") -> None:
    control = _current.get()
    if control is not None:
        if stage is None:
            control.check()
        else:
            control.report(stage, completed, total, unit)


def begin_commit() -> None:
    control = _current.get()
    if control is not None:
        control.begin_commit()
