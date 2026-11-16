# Copyright (c) 2026 Sattarov T.N.
# Licensed under the MIT License
"""Translate reader-declared SCI metadata at the FITS/application boundary."""
from __future__ import annotations

from collections.abc import Mapping
import math

from threei.processing.frame_data import (
    exposure_t,
    frame_metadata_t,
    parameter_origin_t,
    signal_unit_t,
    calibration_step_t,
)


_UNITS: dict[str, signal_unit_t] = {
    "adu": "adu", "electron": "electron", "electrons": "electron",
    "adu/s": "adu/s", "electron/s": "electron/s", "electrons/s": "electron/s",
}


def _header_value(
    primary: Mapping[str, object], science: Mapping[str, object], keys: tuple[str, ...],
) -> tuple[object, parameter_origin_t | None]:
    for label, header in (("SCI", science), ("PRIMARY", primary)):
        for key in keys:
            if key in header:
                return header[key], parameter_origin_t("header", f"{label}:{key}")
    return None, None


def _band_identity(primary, science):
    telescope, telescope_origin = _header_value(primary, science, ("TELESCOP",))
    instrument, instrument_origin = _header_value(primary, science, ("INSTRUME",))
    if not telescope or not instrument or telescope_origin is None or instrument_origin is None:
        return None, None
    for label, header in (("SCI", science), ("PRIMARY", primary)):
        keys = ("FILTER",) if "FILTER" in header else ("FILTER1", "FILTER2")
        if not any(key in header for key in keys):
            continue
        filters = []
        for key in keys:
            if key not in header:
                continue
            value = str(header.get(key, "") or "").strip()
            if not value or value.lower() in ("none", "unknown", "n/a"):
                return None, None
            if value.lower().startswith(("open", "clear")):
                continue
            filters.append(value)
        if not filters:
            return None, None
        identity = f"{str(telescope).strip()}/{str(instrument).strip()}:{'+'.join(filters)}"
        return identity, parameter_origin_t("header", f"{label}:{'+'.join(keys)}; {telescope_origin.description}; {instrument_origin.description}")
    return None, None


def metadata_from_fits(
    primary: Mapping[str, object], science: Mapping[str, object], *,
    science_preparation: str, preparation_notes: tuple[str, ...] = (), calibration: dict | None = None,
) -> frame_metadata_t:
    """Do not infer calibrated units from a telescope, gain or missing BUNIT.

    A mosaic reader may change units without rewriting BUNIT. Until that reader
    supplies confirmed output units, its header unit is retained only as evidence.
    """
    raw_unit, unit_origin = _header_value(primary, science, ("BUNIT",))
    unit_text = str(raw_unit).strip() if raw_unit is not None else None
    unit: signal_unit_t = "unknown"
    notes = list(preparation_notes)
    declared = calibration or {}
    steps = ()
    if declared.get('schema') == 1 and declared.get('unit') in _UNITS:
        unit = _UNITS[declared['unit']]
        unit_origin = parameter_origin_t('derived', str(declared.get('pipeline', 'reader')))
        steps = tuple(calibration_step_t(s['name'], s['status'], parameter_origin_t('derived', str(s['origin'])))
                      for s in declared.get('steps', ()) if s.get('status') in ('applied', 'not_applied', 'unknown'))
        notes.append(f"Calibration: {declared.get('status', 'unknown')}; variance: {declared.get('variance', 'unknown')}")
    elif science_preparation == "header_native":
        unit = _UNITS.get((unit_text or "").lower(), "unknown")
        if unit == "unknown":
            notes.append("SCI units are missing or unsupported; rate conversion is unavailable")
    else:
        notes.append(f"SCI preparation: {science_preparation}; output signal units are unconfirmed")
    value, origin = _header_value(primary, science, ("EXPTIME", "EXPOSURE"))
    exposure = None
    if value is not None and origin is not None:
        try:
            seconds = float(str(value))
        except (TypeError, ValueError, OverflowError):
            seconds = math.nan
        if not isinstance(value, bool) and math.isfinite(seconds) and seconds > 0:
            exposure = exposure_t(seconds, origin)
        else:
            notes.append(f"{origin.description}: invalid exposure {value!r}")
    band_id, band_origin = _band_identity(primary, science)
    return frame_metadata_t(
        band_id=band_id, band_origin=band_origin,
        calibration=steps,
        signal_unit=unit,
        unit_origin=unit_origin if unit != "unknown" else None,
        exposure=exposure,
        raw_signal_unit=unit_text,
        raw_signal_unit_origin=unit_origin,
        preparation_notes=tuple(notes),
    )
