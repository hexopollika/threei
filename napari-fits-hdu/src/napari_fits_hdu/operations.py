"""Optional host integration; FITS services do not depend on a GUI/application."""
from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Any, Callable, Hashable, Protocol
from weakref import WeakKeyDictionary

Progress = Callable[[str, int, int, str], None]
_progress: ContextVar[Progress | None] = ContextVar("fits_progress", default=None)
_commit: ContextVar[Callable[[], None] | None] = ContextVar("fits_commit", default=None)


@contextmanager
def operation_scope(progress: Progress, *, commit: Callable[[], None] | None = None):
    token = _progress.set(progress)
    commit_token = _commit.set(commit)
    try:
        yield
    finally:
        _progress.reset(token)
        _commit.reset(commit_token)


def checkpoint(stage: str, completed: int = 0, total: int = 0, unit: str = "HDUs") -> None:
    progress = _progress.get()
    if progress is not None:
        progress(stage, completed, total, unit)


@dataclass(frozen=True)
class operation_request_t:
    key: Hashable
    title: str
    work: Callable[[], Any]
    apply: Callable[[Any], None]
    fail: Callable[[Exception], None]
    cancel: Callable[[], None]
    modal: bool = False


class operation_host_t(Protocol):
    def submit(self, request: operation_request_t) -> None: ...


_hosts: WeakKeyDictionary = WeakKeyDictionary()


def set_operation_host(viewer, host: operation_host_t | None) -> None:
    if host is None:
        _hosts.pop(viewer, None)
    else:
        _hosts[viewer] = host


def submit(viewer, request: operation_request_t) -> None:
    host = _hosts.get(viewer)
    if host is not None:
        host.submit(request)
        return
    try:
        result = request.work()
        request.apply(result)
    except Exception as exc:
        request.fail(exc)


def begin_commit() -> None:
    checkpoint("Finishing calibrated FITS")
    callback = _commit.get()
    if callback is not None:
        callback()
