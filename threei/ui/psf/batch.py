"""Sequential PSF fitting with bounded asynchronous shared catalogue acquisition."""
from collections.abc import Callable
from dataclasses import dataclass, replace
from functools import partial

from qtpy.QtCore import QTimer

from threei.analysis.gaia import client_t
from threei.ui.psf import catalogue_task, batch_catalogue
from threei.operation import checkpoint, operation_cancelled_t
from threei.processing.compute_manager import compute_manager_t
from threei.processing.stellar_runtime import worker_scope
from threei.ui.common.operation_manager import job_t, operation_manager_t, submit
from threei.ui.psf.task import request_t, result_t, run


@dataclass(frozen=True, slots=True)
class item_t:
    token: int
    name: str
    request: request_t | None
    error: str = ''
    workers: int | None = None


@dataclass(frozen=True, slots=True)
class outcome_t:
    result: result_t | None = None
    error: str = ''
    cancelled: bool = False
    catalogue: catalogue_task.result_t | None = None
    request: request_t | None = None


def attempt(request: request_t, client: client_t, workers: int | None = None,
            *, catalogue: catalogue_task.result_t | None = None) -> outcome_t:
    try:
        if request.candidate_mode == 'gaia':
            checkpoint("Loading Gaia DR3 (cache or server)…")
            if catalogue is None:
                catalogue = catalogue_task.run(
                    catalogue_task.request_t(request.path, request.hdu_index), client)
            request = replace(request, catalogue=catalogue.catalogue.catalogue,
                              catalogue_stamp=catalogue.source_stamp)
        checkpoint("Measuring PSF profiles…")
        with worker_scope(workers):
            return outcome_t(run(request), catalogue=catalogue, request=request)
    except operation_cancelled_t:
        raise
    except Exception as error:
        return outcome_t(error=str(error) or type(error).__name__,
                         catalogue=catalogue, request=request)


class batch_controller_t:
    def __init__(self, viewer, client: client_t, on_result: Callable[[item_t, outcome_t], None],
                 on_finished: Callable[[bool], None]):
        self.viewer = viewer
        self._client = client
        self._on_result = on_result
        self._on_finished = on_finished
        self.manager = compute_manager_t(max_workers=1)
        self.acquisition_manager = compute_manager_t(max_workers=1)
        self.running = False
        self._disposed = False
        self._generation = 0
        self._items: tuple[item_t, ...] = ()
        self._index = 0
        self._fitting = False
        self._planned = False
        self._plan = batch_catalogue.plan_t((), ())
        self._next_group = 0
        self._groups: dict[int, tuple[batch_catalogue.acquired_t, ...] | None] = {}
        self._field_groups: dict[int, int] = {}
        self._planning_errors: dict[int, str] = {}

    @property
    def has_unsettled_work(self) -> bool:
        return (self.running or self.manager.has_unsettled_work
                or self.acquisition_manager.has_unsettled_work)

    def start(self, items: tuple[item_t, ...]):
        if self._disposed or self.running:
            return
        self._generation += 1
        self._items = items
        self._index = 0
        self.running = True
        self._fitting = False
        self._next_group = 0
        self._groups.clear()
        self._field_groups.clear()
        self._planning_errors.clear()
        requests = tuple((index, catalogue_task.request_t(item.request.path, item.request.hdu_index))
                         for index, item in enumerate(items)
                         if item.request is not None and item.request.candidate_mode == 'gaia')
        self._planned = not requests
        if requests:
            submit(self.viewer, self.acquisition_manager, job_t(
                key=('psf-fields', self._generation), title='PSF: preparing Gaia fields',
                task=partial(batch_catalogue.create, requests),
                on_result=partial(self._prepared, self._generation),
                on_error=partial(self._planning_failed, self._generation), modal=True))
        self._advance()

    def _prepared(self, generation: int, plan: batch_catalogue.plan_t):
        if self._disposed or not self.running or generation != self._generation:
            return
        self._plan = plan
        self._planned = True
        self._planning_errors = dict(plan.errors)
        self._field_groups = {entry.index: index for index, fields in enumerate(plan.groups)
                              for entry in fields.entries}
        self._fill()
        self._advance()

    def _planning_failed(self, generation: int, error: Exception):
        if self._disposed or not self.running or generation != self._generation:
            return
        if isinstance(error, operation_cancelled_t):
            self.cancel()
            return
        self._planned = True
        self._plan = batch_catalogue.plan_t((), ())
        self._planning_errors = {index: str(error) or type(error).__name__
                                 for index, item in enumerate(self._items)
                                 if item.request is not None and item.request.candidate_mode == 'gaia'}
        self._advance()

    def _fill(self):
        if not self.running or not self._planned:
            return
        while len(self._groups) < 2 and self._next_group < len(self._plan.groups):
            index = self._next_group
            self._next_group += 1
            self._groups[index] = None
            submit(self.viewer, self.acquisition_manager, job_t(
                key=('psf-catalogue', self._generation, index),
                title=f'PSF: Gaia field group {index+1}/{len(self._plan.groups)}',
                task=partial(batch_catalogue.acquire, self._plan.groups[index], self._client),
                on_result=partial(self._acquired, self._generation, index),
                on_error=partial(self._acquisition_failed, self._generation, index), modal=True))

    def _acquired(self, generation: int, index: int, results: tuple[batch_catalogue.acquired_t, ...]):
        if self._disposed or not self.running or generation != self._generation:
            return
        self._groups[index] = results
        self._advance()

    def _acquisition_failed(self, generation: int, index: int, error: Exception):
        if self._disposed or not self.running or generation != self._generation:
            return
        if isinstance(error, operation_cancelled_t):
            self.cancel()
            return
        results = tuple(batch_catalogue.acquired_t(entry.index, error=str(error) or type(error).__name__)
                        for entry in self._plan.groups[index].entries)
        self._acquired(generation, index, results)

    def _retire(self):
        for index in tuple(self._groups):
            if self._plan.groups[index].entries[-1].index < self._index:
                self._groups.pop(index)
        self._fill()

    def _advance(self):
        if self._disposed or not self.running or self._fitting:
            return
        owner = operation_manager_t.get(self.viewer)
        if self._index > 0 and owner is not None and owner.cancellation_requested:
            self.cancel()
            return
        while self._index < len(self._items):
            item = self._items[self._index]
            catalogue = None
            if item.request is not None and item.request.candidate_mode == 'gaia':
                if not self._planned:
                    return
                error = self._planning_errors.get(self._index)
                if error:
                    self._on_result(item, outcome_t(error=error))
                    self._index += 1
                    self._retire()
                    continue
                group_index = self._field_groups[self._index]
                ready = self._groups.get(group_index)
                if ready is None:
                    return
                acquired = next(value for value in ready if value.index == self._index)
                if acquired.error:
                    self._on_result(item, outcome_t(error=acquired.error))
                    self._index += 1
                    self._retire()
                    continue
                catalogue = acquired.catalogue
            if item.request is not None:
                self._fitting = True
                submit(self.viewer, self.manager, job_t(
                    key=('psf-batch', self._generation, self._index),
                    title=f'PSF {self._index+1}/{len(self._items)} — {item.name}',
                    task=partial(attempt, item.request, self._client, item.workers, catalogue=catalogue),
                    on_result=partial(self._received, self._generation, item),
                    on_error=partial(self._failed, self._generation), modal=True))
                return
            self._on_result(item, outcome_t(error=item.error))
            self._index += 1
            self._retire()
        self._finish(False)

    def _received(self, generation: int, item: item_t, outcome: outcome_t):
        if self._disposed or not self.running or generation != self._generation:
            return
        self._on_result(item, outcome)
        if not self.running or generation != self._generation:
            return
        self._index += 1
        self._fitting = False
        self._retire()
        QTimer.singleShot(0, partial(self._resume, generation))

    def _resume(self, generation: int):
        if generation == self._generation:
            self._advance()

    def _failed(self, generation: int, error: Exception):
        if self._disposed or not self.running or generation != self._generation:
            return
        if isinstance(error, operation_cancelled_t):
            self.cancel()
        else:
            self._received(generation, self._items[self._index], outcome_t(error=str(error)))

    def _finish(self, cancelled: bool):
        self.running = False
        self._fitting = False
        self._items = ()
        self._groups.clear()
        self._field_groups.clear()
        self._planning_errors.clear()
        self._plan = batch_catalogue.plan_t((), ())
        self._on_finished(cancelled)

    def cancel(self):
        if not self.running:
            return
        self._generation += 1
        owner = operation_manager_t.get(self.viewer)
        if owner is not None:
            owner.cancel_for(self.manager)
            owner.cancel_for(self.acquisition_manager)
        for item in self._items[self._index:]:
            self._on_result(item, outcome_t(error='Cancelled; not completed.', cancelled=True))
        self._finish(True)

    def cleanup(self):
        if self._disposed:
            return
        self.cancel()
        self._disposed = True
        self.manager.shutdown(wait=False)
        self.acquisition_manager.shutdown(wait=False)
