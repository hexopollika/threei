"""Viewer-scoped progress; scheduling and result ownership remain with each feature."""
from __future__ import annotations

from dataclasses import dataclass, field
from time import monotonic
from typing import Any, Callable, Hashable, Iterator

from qtpy.QtCore import QTimer
from qtpy.QtWidgets import QApplication

from threei.operation import operation_control_t, operation_cancelled_t, scope
from threei.processing.compute_manager import compute_manager_t
from threei.ui.common.operation_dialog import operation_dialog_t
from threei.ui.common.viewer_component_base import viewer_component_t


@dataclass(frozen=True)
class job_t:
    key: Hashable
    title: str
    task: Callable[[], Any]
    on_result: Callable[[Any], None]
    on_error: Callable[[Exception], None] | None = None
    modal: bool = False


@dataclass(eq=False)
class _task_t:
    owner: operation_manager_t
    manager: compute_manager_t
    job: job_t
    control: operation_control_t = field(default_factory=operation_control_t)
    generation: int = 0

    def run(self):
        with scope(self.control):
            self.control.report(self.job.title)
            return self.job.task()

    def apply(self, result):
        if self.owner.disposed:
            return
        try:
            if self.owner.cancellation_requested:
                self.control.cancel()
            self.control.check()
            self.control.report("Applying result…")
            self.job.on_result(result)
        except Exception as exc:
            self.fail(exc)
        else:
            self.owner.complete(self)

    def fail(self, error: Exception):
        if self.owner.disposed:
            return
        try:
            if self.job.on_error is not None:
                self.job.on_error(error)
        except Exception as callback_error:
            error = callback_error
        finally:
            self.owner.complete(self, error)


@dataclass(frozen=True)
class _gui_job_t:
    key: Hashable
    title: str
    modal: bool = False


@dataclass(eq=False)
class _gui_task_t:
    owner: operation_manager_t
    job: _gui_job_t
    steps: Iterator[None]
    control: operation_control_t = field(default_factory=operation_control_t)
    manager: None = None
    generation: int = 0

    def advance(self):
        if self.owner.disposed or self not in self.owner._tasks:
            self.close()
            return
        try:
            if self.owner.cancellation_requested:
                self.control.cancel()
            self.control.check()
            with scope(self.control):
                next(self.steps)
        except StopIteration:
            self.owner.complete(self)
        except Exception as exc:
            self.owner.complete(self, exc)
        else:
            QTimer.singleShot(1, self.advance)

    def close(self):
        close = getattr(self.steps, "close", None)
        if callable(close):
            close()


def submit(viewer, manager: compute_manager_t | None, job: job_t) -> None:
    try:
        owner = operation_manager_t.get(viewer) if viewer is not None else None
    except TypeError:
        owner = None  # Non-viewer standalone hosts cannot own viewer components.
    if owner is not None:
        owner.submit(manager, job)
    elif manager is not None:
        manager.submit_latest(job.key, job.task, job.on_result, job.on_error)
    else:
        job.on_result(job.task())


class operation_manager_t(viewer_component_t):
    SHOW_DELAY = 0.5
    SETTLE_DELAY = 0.25

    def __init__(self, viewer):
        self.viewer = viewer
        self.disposed = False
        self.compute_manager = compute_manager_t(max_workers=2)
        self._tasks: list[_task_t | _gui_task_t] = []
        self._dialog: operation_dialog_t | None = None
        self._errors: list[Exception] = []
        self._started = 0.0
        self._settled = 0.0
        self._modal = False
        self._cancelled = False
        self._timer = QTimer(viewer.window._qt_window)
        self._timer.setInterval(50)
        self._timer.timeout.connect(self._poll)
        viewer.window._qt_window.destroyed.connect(self.cleanup)

    @property
    def cancellation_requested(self) -> bool:
        return self._cancelled or (self._dialog is not None and self._dialog.control.cancelled)

    @property
    def has_unsettled_work(self) -> bool:
        return bool(self._tasks) or self.compute_manager.has_unsettled_work

    def submit(self, manager: compute_manager_t | None, job: job_t):
        if self.disposed:
            return
        manager = manager if manager is not None else self.compute_manager
        task = _task_t(self, manager, job)
        self._track(task)
        if self.cancellation_requested:
            task.control.cancel()
        try:
            task.generation = manager.submit_latest(job.key, task.run, task.apply, task.fail)
        except Exception as exc:
            task.fail(exc)

    def run_gui(self, key: Hashable, title: str, steps: Iterator[None]) -> None:
        """Keep the common dialog alive while bounded GUI steps yield to Qt."""
        task = _gui_task_t(self, _gui_job_t(key, title), steps)
        if self.disposed:
            task.close()
            return
        task.control.report(title)
        self._track(task)
        QTimer.singleShot(1, task.advance)

    def _track(self, task: _task_t | _gui_task_t) -> None:
        for previous in tuple(self._tasks):
            if previous.manager is task.manager and previous.job.key == task.job.key:
                previous.control.cancel()
                self.complete(previous)
        if not self._timer.isActive():
            self._started = monotonic()
            self._modal = False
            self._cancelled = False
            self._errors.clear()
            self._timer.start()
        self._modal |= task.job.modal
        if task.job.modal and self._dialog is not None and not self._dialog.isModal():
            self._dialog.hide()
            self._dialog.watch(modal=True, started=self._started)
        self._tasks.append(task)

    def cancel_for(self, manager: compute_manager_t) -> None:
        """Request cancellation without forgetting workers that still own files."""
        for task in self._tasks:
            if task.manager is manager:
                task.control.cancel()

    def complete(self, task: _task_t | _gui_task_t, error: Exception | None = None):
        if task not in self._tasks:
            return
        self._tasks.remove(task)
        if isinstance(task, _gui_task_t):
            task.close()
        self._settled = monotonic()
        if error is not None and not isinstance(error, operation_cancelled_t):
            self._errors.append(error)

    def _poll(self):
        if self.disposed:
            return
        for task in tuple(self._tasks):
            if task.manager is not None and task.generation and not task.manager.is_current(task.job.key, task.generation):
                task.control.cancel()
                self.complete(task)
        if self._dialog is not None and self._dialog.control.cancelled:
            self._cancelled = True
        if self._cancelled:
            for task in self._tasks:
                task.control.cancel()
        now = monotonic()
        if not self._tasks:
            if now - self._settled < self.SETTLE_DELAY:
                return
            if self._errors and self._dialog is None:
                if QApplication.activeModalWidget() is not None:
                    return
                self._show()
            if self._dialog is not None:
                self._dialog.finish_watch(self._errors[0] if self._errors else None)
                self._dialog = None
            self._timer.stop()
            return
        if self._dialog is None and now - self._started >= self.SHOW_DELAY:
            if QApplication.activeModalWidget() is None:
                self._show()
        if self._dialog is not None and not self._cancelled:
            task = self._tasks[0]
            self._dialog.button.setText("Cancel all" if len(self._tasks) > 1 else "Cancel")
            value = task.control.progress
            stage = f"{task.job.title}: {value.stage}" if value.stage != task.job.title else value.stage
            if len(self._tasks) > 1:
                stage += f" ({len(self._tasks)} tasks)"
            self._dialog.control.report(stage, value.completed, value.total, value.unit)

    def _show(self):
        self._dialog = operation_dialog_t(self.viewer.window._qt_window, "Processing")
        self._dialog.watch(modal=self._modal, started=self._started)

    def cleanup(self, *_args):
        if self.disposed:
            return
        self.disposed = True
        self._timer.stop()
        for task in tuple(self._tasks):
            task.control.cancel()
            self.complete(task)
        self._tasks.clear()
        self.compute_manager.shutdown(wait=False)
        if self._dialog is not None:
            self._dialog.dispose()
            self._dialog = None
        type(self).clear(self.viewer)
