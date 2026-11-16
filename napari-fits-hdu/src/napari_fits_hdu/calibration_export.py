"""Explicit native-grid calibrated FITS product, independent of later master paths."""
from __future__ import annotations

import hashlib
import os
from pathlib import Path
import tempfile
from typing import Any, cast

from astropy.io import fits

from .gmos_calibration import prepare, masters_t, declaration
from .operations import checkpoint, begin_commit


def calibrate_gmos_file(source: str, destination: str, *, bias: str | None = None, flat: str | None = None) -> dict:
    target = Path(destination).resolve()
    if target == Path(source).resolve() or target.exists():
        raise ValueError('Choose a new output FITS; existing files are never overwritten')
    with fits.open(source, memmap=False) as hdul:
        result = prepare(hdul, masters_t(bias, flat))
        if result is hdul:
            raise ValueError('Select original raw GMOS amplifier data for calibration')
        try:
            checkpoint('Writing calibrated FITS')
            cast(Any, result[0]).header['T3SOURCE'] = Path(source).name
            cast(Any, result[0]).header['T3SHA256'] = hashlib.sha256(Path(source).read_bytes()).hexdigest()
            fd, temp = tempfile.mkstemp(prefix='.threei-cal-', suffix='.fits', dir=target.parent)
            os.close(fd)
            try:
                result.writeto(temp, overwrite=True, checksum=True)
                begin_commit()
                # Atomic no-clobber publish on the same filesystem.
                os.link(temp, target)
            finally:
                Path(temp).unlink(missing_ok=True)
            return declaration(result)
        finally:
            result.close()
