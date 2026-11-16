"""Verified FITS-writer semantics at the instrument boundary."""
from collections.abc import Mapping

import numpy as np

from threei.processing.psf_motion import rates_t


def from_header(header: Mapping) -> rates_t | None:
    # Verified seqexec bf7bc72f: DiffRA is seconds of RA time per second;
    # DiffDec is arcseconds per second. TRKEQUIN is TrackEq, NOT DiffEquinox.
    # Do not extend the rule to unverified writers/instruments by guessing units.
    if (str(header.get('SEQEXVER', '')).strip() != '20250625-bf7bc72f'
            or not str(header.get('INSTRUME', '')).strip().upper().startswith('GMOS')):
        return None
    frame = str(header.get('TRKFRAME', '')).strip().upper()
    if frame not in ('FK5', 'APPT'):
        return None
    try:
        ra = float(header['RATRACK'])*15/3600
        dec = float(header['DECTRACK'])/3600
    except (KeyError, TypeError, ValueError):
        return None
    if not np.all(np.isfinite((ra, dec))):
        return None
    return rates_t(frame, ra, dec, 'Gemini seqexec 20250625-bf7bc72f: TRKFRAME/RATRACK/DECTRACK')
