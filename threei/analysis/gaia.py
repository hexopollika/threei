"""Bounded Gaia DR3 queries and a window-lifetime cache, independent of Qt/FITS."""
from collections import OrderedDict
from concurrent.futures import Future, TimeoutError as future_timeout_t
from dataclasses import dataclass
from datetime import datetime, timezone
import csv
from io import StringIO
import math
from threading import Lock
from time import monotonic
from urllib.parse import urlencode
from urllib.request import urlopen

import numpy as np
from astropy.coordinates import SkyCoord, ICRS, CartesianRepresentation
from typing import cast

from threei.operation import checkpoint, operation_cancelled_t
from threei.source_geometry import geometry_t

ENDPOINT = "https://gea.esac.esa.int/tap-server/tap/sync"
ROW_LIMIT = 10000
BYTE_LIMIT = 8 * 1024 * 1024
_COLUMNS = ("source_id", "ref_epoch", "ra", "dec", "pmra", "pmdec", "parallax",
            "phot_g_mean_mag", "ruwe")


@dataclass(frozen=True, slots=True)
class cone_t:
    ra_deg: float
    dec_deg: float
    radius_deg: float

    def query(self) -> str:
        if (not all(math.isfinite(v) for v in (self.ra_deg, self.dec_deg, self.radius_deg))
                or not 0 <= self.ra_deg < 360 or not -90 <= self.dec_deg <= 90
                or not 0 < self.radius_deg <= 1):
            raise ValueError("Gaia requires a finite field with radius at most 1 degree")
        return (f"SELECT TOP {ROW_LIMIT+1} " + ",".join(_COLUMNS)
                + " FROM gaiadr3.gaia_source WHERE 1=CONTAINS(POINT('ICRS',ra,dec),"
                + f"CIRCLE('ICRS',{self.ra_deg:.10f},{self.dec_deg:.10f},{self.radius_deg:.10f}))"
                + " ORDER BY phot_g_mean_mag")


def field_cone(geometry: geometry_t) -> cone_t:
    sky = geometry.footprint()
    coordinates = cast(ICRS, sky.frame)
    cartesian = cast(CartesianRepresentation, coordinates.represent_as(CartesianRepresentation))
    vector = np.mean(np.asarray(cartesian.xyz.value), axis=1)
    if not np.all(np.isfinite(vector)) or np.linalg.norm(vector) < 0.1:
        raise ValueError("Source footprint cannot define a small Gaia field")
    ra = float(np.degrees(np.arctan2(vector[1], vector[0])) % 360)
    dec = float(np.degrees(np.arctan2(vector[2], np.hypot(vector[0], vector[1]))))
    origin = SkyCoord(ra, dec, unit="deg", frame="icrs")
    # Margin is an acquisition margin, not a matching tolerance or WCS correction.
    cone = cone_t(ra, dec, float(np.max(np.asarray(origin.separation(sky).deg))) + 0.015)
    cone.query()
    return cone


@dataclass(frozen=True, slots=True)
class source_t:
    source_id: str
    ref_epoch: float
    ra_deg: float
    dec_deg: float
    pmra: float | None
    pmdec: float | None
    parallax: float | None
    g_mag: float | None
    ruwe: float | None


@dataclass(frozen=True, slots=True)
class catalogue_t:
    sources: tuple[source_t, ...]
    query: str
    retrieved_utc: str
    endpoint: str = ENDPOINT


@dataclass(frozen=True, slots=True)
class result_t:
    catalogue: catalogue_t
    cached: bool


def _optional_number(value: str | None) -> float | None:
    if value is None or not value.strip() or value.strip().lower() in ("null", "nan"):
        return None
    number = float(value)
    if not math.isfinite(number):
        raise ValueError("Nonfinite Gaia value")
    return number


class catalogue_incomplete_t(ValueError):
    """A complete smaller field may still be acquired after a union overflow."""


def parse_csv(body: bytes) -> tuple[source_t, ...]:
    if len(body) > BYTE_LIMIT:
        raise catalogue_incomplete_t("Gaia response exceeds the size limit")
    reader = csv.DictReader(StringIO(body.decode("utf-8-sig")))
    if reader.fieldnames is None or not set(_COLUMNS).issubset(reader.fieldnames):
        raise ValueError("Gaia returned an invalid catalogue response")
    sources = []
    seen = set()
    for row in reader:
        checkpoint()
        if None in row or any(row[key] is None for key in _COLUMNS):
            raise ValueError("Incomplete Gaia catalogue row")
        source_id = row["source_id"]
        if not source_id or not source_id.isdecimal() or source_id in seen:
            raise ValueError("Invalid or duplicate Gaia source identifier")
        epoch, ra, dec = (float(row[key]) for key in ("ref_epoch", "ra", "dec"))
        if not all(math.isfinite(v) for v in (epoch, ra, dec)) or not (0 <= ra < 360 and -90 <= dec <= 90):
            raise ValueError("Invalid Gaia coordinates or epoch")
        source = source_t(source_id, epoch, ra, dec,
                          *(_optional_number(row[key]) for key in _COLUMNS[4:]))
        sources.append(source)
        seen.add(source_id)
        if len(sources) > ROW_LIMIT:
            raise catalogue_incomplete_t("Gaia field exceeds 10000 sources; catalogue is incomplete")
    return tuple(sources)


class client_t:
    """Cache only complete successful queries; refresh failure keeps the old entry."""
    def __init__(self):
        self._entries: OrderedDict[str, catalogue_t] = OrderedDict()
        self._lock = Lock()
        self._pending: dict[str, Future[catalogue_t]] = {}
        self._disposed = False

    def reuse(self, cones: tuple[cone_t, ...]) -> tuple[result_t, ...] | None:
        """Reuse an entire group only when every original field is already complete."""
        queries = tuple(cone.query() for cone in cones)
        checkpoint("Checking cached Gaia fields…")
        with self._lock:
            if self._disposed:
                raise RuntimeError("Gaia client is closed")
            if not all(query in self._entries for query in queries):
                return None
            for query in queries:
                self._entries.move_to_end(query)
            return tuple(result_t(self._entries[query], True) for query in queries)

    def load(self, cone: cone_t, *, refresh: bool = False) -> result_t:
        query = cone.query()
        while True:
            checkpoint("Checking Gaia catalogue cache…")
            with self._lock:
                if self._disposed:
                    raise RuntimeError("Gaia client is closed")
                if not refresh and query in self._entries:
                    self._entries.move_to_end(query)
                    return result_t(self._entries[query], True)
                pending = self._pending.get(query)
                leader = pending is None
                if pending is None:
                    pending = Future()
                    self._pending[query] = pending
            if leader:
                try:
                    catalogue = self._fetch(query)
                    checkpoint()
                    with self._lock:
                        if self._disposed:
                            raise RuntimeError("Gaia client is closed")
                        self._entries[query] = catalogue
                        self._entries.move_to_end(query)
                        while len(self._entries) > 16:
                            self._entries.popitem(last=False)
                        pending.set_result(catalogue)
                    return result_t(catalogue, False)
                except Exception as error:
                    with self._lock:
                        if not pending.done():
                            pending.set_exception(error)
                    raise
                finally:
                    with self._lock:
                        if self._pending.get(query) is pending:
                            self._pending.pop(query)
            try:
                while True:
                    checkpoint("Waiting for the shared Gaia request…")
                    with self._lock:
                        if self._disposed:
                            raise RuntimeError("Gaia client is closed")
                    try:
                        catalogue = pending.result(timeout=.05)
                        checkpoint()
                        return result_t(catalogue, False)
                    except future_timeout_t:
                        if pending.done():
                            raise
            except operation_cancelled_t:
                # A cancelled leader does not cancel an independent live waiter.
                checkpoint()

    def _fetch(self, query: str) -> catalogue_t:
        checkpoint("Requesting Gaia DR3…")
        url = ENDPOINT + "?" + urlencode({"REQUEST": "doQuery", "LANG": "ADQL",
                                          "FORMAT": "csv", "QUERY": query, "MAXREC": ROW_LIMIT+1})
        started = monotonic()
        chunks = []
        count = 0
        # Every socket operation is bounded; cancellation checked between reads.
        with urlopen(url, timeout=10) as response:
            while True:
                checkpoint("Receiving Gaia DR3…", count, 0, "bytes")
                if monotonic() - started > 40:
                    raise TimeoutError("Gaia request exceeded 40 seconds")
                chunk = response.read(65536)
                if not chunk:
                    break
                count += len(chunk)
                if count > BYTE_LIMIT:
                    raise catalogue_incomplete_t("Gaia response exceeds the size limit")
                chunks.append(chunk)
        checkpoint("Validating Gaia catalogue…")
        sources = parse_csv(b"".join(chunks))
        catalogue = catalogue_t(sources, query, datetime.now(timezone.utc).isoformat(timespec="seconds"))
        return catalogue

    def cleanup(self):
        with self._lock:
            self._disposed = True
            self._entries.clear()
            for pending in self._pending.values():
                if not pending.done():
                    pending.set_exception(RuntimeError('Gaia client is closed'))
            self._pending.clear()
