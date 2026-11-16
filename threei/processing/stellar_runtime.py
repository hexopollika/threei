"""Bounded profile workers with inherited cancellation and shared BLAS limits."""
from concurrent.futures import ThreadPoolExecutor, wait, FIRST_COMPLETED
from contextlib import contextmanager
from contextvars import ContextVar, copy_context
from os import cpu_count
from threading import Lock
from typing import Callable, TypeVar

from threadpoolctl import threadpool_limits

from threei.operation import checkpoint
_result_t = TypeVar('_result_t')


_blas_lock = Lock()
_worker_limit: ContextVar[int | None] = ContextVar('stellar_worker_limit', default=None)


def capacity() -> int:
    """Available fit workers, reserving one logical CPU for other work."""
    return max(1, (cpu_count() or 1)-1)


@contextmanager
def worker_scope(limit: int | None):
    """Execution-only limit inherited by this batch; None derives Auto from system CPU count."""
    if limit is not None and (type(limit) is not int or limit < 1):
        raise ValueError('PSF worker limit must be a positive integer')
    token = _worker_limit.set(limit)
    try:
        yield
    finally:
        _worker_limit.reset(token)


@contextmanager
def blas_scope():
    # Some backends have process-wide limits, MKL also has thread-local state.
    # Serialize diagnostic batches so one cannot restore limits under another.
    while not _blas_lock.acquire(timeout=.05):
        checkpoint()
    try:
        checkpoint()
        with threadpool_limits(limits=1, user_api='blas'):
            yield
    finally:
        _blas_lock.release()


def run(compare: Callable[[int], _result_t], count: int,
        stage: str, *, parallel: bool, unit: str = 'stars') -> list[_result_t]:
    """Report completion order, return source order; never return partial results."""
    checkpoint(stage, 0, count, unit)
    if not count:
        return []
    available = capacity()
    limit = _worker_limit.get()
    workers = min(available if limit is None else limit, available, count) if parallel else 1
    results: dict[int, _result_t] = {}
    with blas_scope():
        if workers == 1:
            for index in range(count):
                checkpoint()
                results[index] = compare(index)
                checkpoint(stage, len(results), count, unit)
        else:
            pool = ThreadPoolExecutor(max_workers=workers, thread_name_prefix='stellar-fit',
                                      initializer=threadpool_limits, initargs=(1, 'blas'))
            pending = {}
            next_index = 0
            try:
                while next_index < count or pending:
                    checkpoint()
                    while next_index < count and len(pending) < workers:
                        context = copy_context()
                        future = pool.submit(context.run, compare, next_index)
                        pending[future] = next_index
                        next_index += 1
                    done, _ = wait(pending, timeout=.05, return_when=FIRST_COMPLETED)
                    for future in done:
                        index = pending.pop(future)
                        results[index] = future.result()
                        checkpoint(stage, len(results), count, unit)
            finally:
                pool.shutdown(wait=True, cancel_futures=True)
    return [results[index] for index in range(count)]
