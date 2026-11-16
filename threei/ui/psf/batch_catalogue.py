"""Geometry-only batch planning and bounded complete Gaia group acquisition."""
from dataclasses import dataclass

from threei.analysis.gaia import client_t, catalogue_incomplete_t, result_t as gaia_result_t
from threei.analysis.gaia_fields import cover, group, select
from threei.operation import checkpoint, operation_cancelled_t
from threei.ui.psf import catalogue_task


@dataclass(frozen=True, slots=True)
class entry_t:
    index: int
    field: catalogue_task.field_t


@dataclass(frozen=True, slots=True)
class group_t:
    entries: tuple[entry_t, ...]


@dataclass(frozen=True, slots=True)
class plan_t:
    groups: tuple[group_t, ...]
    errors: tuple[tuple[int, str], ...]


@dataclass(frozen=True, slots=True)
class acquired_t:
    index: int
    catalogue: catalogue_task.result_t | None = None
    error: str = ''


def create(requests: tuple[tuple[int, catalogue_task.request_t], ...]) -> plan_t:
    entries, errors = [], []
    for completed, (index, request) in enumerate(requests):
        checkpoint('Reading PSF batch field geometry…', completed, len(requests), 'frames')
        try:
            entries.append(entry_t(index, catalogue_task.inspect(request)))
        except operation_cancelled_t:
            raise
        except Exception as error:
            errors.append((index, str(error) or type(error).__name__))
    cones = tuple(entry.field.cone for entry in entries)
    groups = tuple(group_t(tuple(entries[index] for index in indices)) for indices in group(cones))
    return plan_t(groups, tuple(errors))


def acquire(fields: group_t, client: client_t) -> tuple[acquired_t, ...]:
    checkpoint('Loading shared Gaia catalogue…')
    entries = fields.entries
    try:
        cones = tuple(entry.field.cone for entry in entries)
        refresh = any(entry.field.request.refresh for entry in entries)
        catalogues = None if refresh else client.reuse(cones)
        if catalogues is None:
            raw = client.load(cover(cones), refresh=refresh)
            catalogues = (raw,)*len(entries)
    except catalogue_incomplete_t as error:
        if len(entries) == 1:
            return (acquired_t(entries[0].index, error=str(error)),)
        # Never use a truncated union. Smaller complete acquisitions keep field semantics.
        middle = len(entries)//2
        return acquire(group_t(entries[:middle]), client)+acquire(group_t(entries[middle:]), client)
    except operation_cancelled_t:
        raise
    except Exception as error:
        if len(entries) > 1:
            # A failed shared request must not discard fields that can succeed alone.
            return tuple(result for entry in entries
                         for result in acquire(group_t((entry,)), client))
        return (acquired_t(entries[0].index, error=str(error) or type(error).__name__),)
    results = []
    for entry, raw in zip(entries, catalogues):
        checkpoint()
        try:
            catalogue = gaia_result_t(select(raw.catalogue, entry.field.cone), raw.cached)
            results.append(acquired_t(entry.index, catalogue_task.bind(entry.field, catalogue)))
        except operation_cancelled_t:
            raise
        except Exception as error:
            results.append(acquired_t(entry.index, error=str(error) or type(error).__name__))
    return tuple(results)
