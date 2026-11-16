"""Conservative header epoch for catalogue registration, with explicit precedence."""
from collections.abc import Mapping
import math
from typing import cast

from astropy.time import Time
from astropy import units as u

from threei.analysis.astrometry import epoch_t


def _start(header: Mapping, primary: Mapping) -> tuple[Time, str] | None:
    scale = str(header.get("TIMESYS", primary.get("TIMESYS", "UTC"))).strip().lower()
    if scale not in ("utc", "tai", "tt", "tdb", "tcb", "tcg"):
        raise ValueError(f"Unsupported TIMESYS: {scale}")
    if "MJD-OBS" in header:
        value = float(header["MJD-OBS"])
        if not math.isfinite(value):
            raise ValueError("Invalid MJD-OBS")
        return Time(value, format="mjd", scale=scale), "MJD-OBS"
    if "DATE-OBS" not in header:
        return None
    text = str(header["DATE-OBS"]).strip()
    if len(text) == 10:
        clock = header.get("TIME-OBS", header.get("UTSTART"))
        if clock is None:
            raise ValueError("DATE-OBS has no time of day")
        text += "T"+str(clock).strip()
    return Time(text, scale=scale), "DATE-OBS"


def from_headers(primary: Mapping, science: Mapping) -> epoch_t:
    notes = []
    if "TIMESYS" not in primary and "TIMESYS" not in science:
        notes.append("TIMESYS absent; FITS default UTC used.")
    try:
        selected = _start(science, primary)
        origin = "SCI"
        if selected is None:
            selected = _start(primary, primary)
            origin = "PRIMARY"
        if selected is None:
            return epoch_t(None, "", ("No observation timestamp in source FITS.",))
        start, keyword = selected
        if origin == "SCI":
            try:
                other = _start(primary, primary)
                if other is not None:
                    seconds = abs(cast(float, (start-other[0]).to_value(u.s)))
                    if seconds > 1:
                        notes.append(f"SCI/PRIMARY timestamps differ by {seconds:.1f} s; SCI used.")
            except (ValueError, TypeError, OverflowError):
                notes.append("PRIMARY timestamp invalid; SCI used.")
        exposure = None
        for header in (science, primary):
            key = next((k for k in ("EXPTIME", "EXPOSURE") if k in header), None)
            if key is not None:
                try:
                    value = float(header[key])
                    if math.isfinite(value) and value > 0:
                        exposure = value
                except (ValueError, TypeError):
                    pass
                break
        origin += ":"+keyword
        if exposure is not None:
            start = cast(Time, start + exposure/2*u.s)
            origin += " + exposure/2"
        else:
            notes.append("Exposure unknown; header timestamp used without midpoint correction.")
        return epoch_t(str(cast(Time, start.utc).isot), origin, tuple(notes))
    except (ValueError, TypeError, OverflowError) as error:
        return epoch_t(None, "", (str(error),))
