"""Header-only, source-HDU information for the inspection panel."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any
import math

from astropy.io import fits
from astropy.wcs import WCS

EMPTY = "—"
BASIC_FIELDS = ("Object", "Telescope", "Instrument", "Date / Time", "Exposure", "Filter", "Size (HDU)", "Scale (HDU)", "Binning")
DETAIL_FIELDS = ("HDU", "Detector", "Data type (HDU)", "Signal units", "WCS", "Related HDUs", "Layer", "Layer size", "Layer dtype", "File")


@dataclass(frozen=True, slots=True)
class inspection_t:
    indices: tuple[int, ...]
    labels: tuple[str, ...]
    fields: tuple[tuple[str, str], ...]


def _text(header: fits.Header, *keys: str) -> str:
    for key in keys:
        value = header.get(key)
        if value is not None and str(value).strip():
            return str(value).strip()
    return EMPTY


def _value(primary: fits.Header, selected: fits.Header, *keys: str) -> str:
    value = _text(selected, *keys)
    return _text(primary, *keys) if value == EMPTY else value


def dimensions(shape) -> str:
    return " × ".join(str(size) for size in reversed(shape)) + " px" if shape else EMPTY


def _time(primary: fits.Header, selected: fits.Header) -> str:
    # Keep the date/time pair from one header; never combine different exposures.
    timing = selected if any(_text(selected, key) != EMPTY for key in ("DATE-OBS", "MJD-OBS", "EXPSTART")) else primary
    value = _text(timing, "DATE-OBS")
    if value != EMPTY:
        clock = _text(timing, "TIME-OBS", "UTSTART")
        if "T" not in value and " " not in value and clock != EMPTY:
            value += "T" + clock
    else:
        for key in ("MJD-OBS", "EXPSTART"):
            value = _text(timing, key)
            if value != EMPTY:
                value = f"{key} {value}"
                break
    if value == EMPTY:
        return EMPTY
    system = _text(timing, "TIMESYS")
    if system == EMPTY:
        system = _text(primary, "TIMESYS")
    return f"{value} ({system if system != EMPTY else 'time scale unspecified'})"


def summarize(hdul: fits.HDUList, index: int) -> tuple[tuple[str, str], ...]:
    primary_hdu: Any = hdul[0]
    selected_hdu: Any = hdul[index]
    primary: fits.Header = primary_hdu.header
    selected: fits.Header = selected_hdu.header
    naxis = int(str(selected.get("NAXIS", 0)))
    shape = tuple(int(str(selected.get(f"NAXIS{axis}", 0))) for axis in range(naxis, 0, -1))
    exposure = _value(primary, selected, "EXPTIME", "EXPOSURE")
    try:
        seconds = float(exposure)
        exposure = f"{seconds:g} s" if math.isfinite(seconds) and seconds >= 0 else EMPTY
    except ValueError:
        exposure = EMPTY
    # Prefer extension filter configuration as a group, then Primary.
    filters = selected if any(_text(selected, key) != EMPTY for key in ("FILTER", "FILTER1", "FILTER2")) else primary
    filter_name = _text(filters, "FILTER")
    if filter_name == EMPTY:
        filter_name = " / ".join(dict.fromkeys(_text(filters, key) for key in ("FILTER1", "FILTER2") if _text(filters, key) != EMPTY)) or EMPTY
    bins = selected if any(_text(selected, key) != EMPTY for key in ("CCDSUM", "BINNING", "XBINNING", "YBINNING", "CCDXBIN", "CCDYBIN")) else primary
    binning = _text(bins, "CCDSUM", "BINNING")
    if binning == EMPTY:
        x, y = _text(bins, "XBINNING", "CCDXBIN"), _text(bins, "YBINNING", "CCDYBIN")
        if x != EMPTY and y != EMPTY:
            binning = f"{x} × {y}"
    scale, wcs_info = EMPTY, "Not available"
    try:
        # Use the HDU coordinate system, never a mixture of Primary/extension WCS.
        wcs = WCS(selected)
        if wcs.has_celestial:
            celestial = wcs.celestial
            values = [float(value.to_value("arcsec")) for value in celestial.proj_plane_pixel_scales()]
            if all(math.isfinite(value) and value > 0 for value in values):
                scale = " × ".join(f"{value:.4g}" for value in values) + " arcsec/px"
            wcs_info = " / ".join(celestial.wcs.ctype)
    except (ValueError, TypeError, KeyError):
        wcs_info = "Unavailable / invalid"
    related = []
    extver = selected.get("EXTVER")
    for number, hdu in enumerate(hdul):
        name = str(hdu.header.get("EXTNAME", "")).upper()
        if name in ("SCI", "ERR", "VAR", "DQ") and (extver is None or hdu.header.get("EXTVER") == extver):
            related.append(f"{name} [{number}]")
    bitpix = _text(selected, "BITPIX")
    dtype = {"8": "uint8", "16": "int16", "32": "int32", "64": "int64", "-32": "float32", "-64": "float64"}.get(bitpix, EMPTY)
    if selected.get("BSCALE", 1) != 1 or selected.get("BZERO", 0) != 0:
        dtype += f"; BSCALE={selected.get('BSCALE', 1)}, BZERO={selected.get('BZERO', 0)}"
    return tuple({
        "Object": _value(primary, selected, "OBJECT", "TARGNAME"),
        "Telescope": _value(primary, selected, "TELESCOP"),
        "Instrument": _value(primary, selected, "INSTRUME"),
        "Date / Time": _time(primary, selected),
        "Exposure": exposure,
        "Filter": filter_name,
        "Size (HDU)": dimensions(shape),
        "Scale (HDU)": scale,
        "Binning": binning,
        "HDU": f"{index}: {selected_hdu.name}" + (f" (EXTVER {extver})" if extver is not None else ""),
        "Detector": _value(primary, selected, "DETECTOR", "CCDNAME"),
        "Data type (HDU)": dtype,
        "Signal units": _value(primary, selected, "BUNIT"),
        "WCS": wcs_info,
        "Related HDUs": ", ".join(related) or EMPTY,
    }.items())
