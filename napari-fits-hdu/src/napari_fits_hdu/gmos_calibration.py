"""Native-pixel GMOS signal preparation; no sky-level equalization or resampling."""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import re
from typing import Any, cast

import numpy as np
from astropy.io import fits

from .gmos_detector import amplifier
from .operations import checkpoint

PIPELINE = 'gmos-native-1'
BAD, SATURATED, CAL_BAD, OVER_BAD = 1, 4, 8, 16
_PROCESSED = ('PREPARE', 'GPREPARE', 'BIASCOR', 'BIASCORR', 'FLATCOR', 'FLATCORR', 'ADUTOELE',
              'SUBOVER', 'TRIMOVER', 'OVERSUB', 'OVERSCOR', 'TRIMMED', 'MOSAIC', 'TILEARRY', 'TILED', 'GGAIN')


@dataclass(frozen=True)
class masters_t:
    bias: str | None = None
    flat: str | None = None


def section(value: str, shape: tuple[int, ...]) -> tuple[slice, slice]:
    match = re.fullmatch(r'\[\s*(\d+)\s*:\s*(\d+)\s*,\s*(\d+)\s*:\s*(\d+)\s*\]', str(value))
    if match is None:
        raise ValueError(f'Invalid detector section: {value}')
    x1, x2, y1, y2 = map(int, match.groups())
    if x1 > x2 or y1 > y2 or x1 < 1 or y1 < 1 or x2 > shape[1] or y2 > shape[0]:
        raise ValueError(f'Unsupported/out-of-bounds data section: {value}')
    return slice(y1-1, y2), slice(x1-1, x2)


def _unit(header) -> str:
    return str(header.get('BUNIT', '')).strip().lower()


def _indices(hdul):
    return [i for i, h in enumerate(hdul) if i and h.data is not None
            and np.ndim(h.data) == 2 and str(h.header.get('EXTNAME', '')).upper() in ('', 'SCI')]


def declaration(hdul) -> dict:
    raw = cast(Any, hdul[0]).header.get('T3PROV')
    return json.loads(raw) if raw else {}


def _master(path, kind, source, indices):
    if path is None:
        return {}, None
    p = Path(path)
    checksum = hashlib.sha256(p.read_bytes()).hexdigest()
    with fits.open(p, memmap=False) as master:
        ph = cast(Any, master[0]).header
        if ph.get('INSTRUME') != source[0].header.get('INSTRUME') or ph.get('DETECTOR') != source[0].header.get('DETECTOR'):
            raise ValueError(f'{kind}: instrument/detector mismatch')
        if str(ph.get('OBSTYPE', '')).upper() != kind.upper():
            raise ValueError(f'{kind}: expected a processed master with OBSTYPE={kind.upper()}')
        if kind == 'flat':
            for key in ('FILTER1', 'FILTER2', 'FILTER'):
                if source[0].header.get(key) != ph.get(key):
                    raise ValueError(f'flat: {key} mismatch')
        for key in ('AMPINTEG',):
            if ph.get(key) != source[0].header.get(key):
                raise ValueError(f'{kind}: {key} readout mismatch')
        result = {}
        mids = _indices(master)
        for i in indices:
            h = source[i].header
            matches = [j for j in mids if cast(Any, master[j]).header.get('AMPNAME') == h.get('AMPNAME')]
            if len(matches) != 1:
                raise ValueError(f'{kind}: require one native amplifier extension for {h.get("AMPNAME")}')
            j = matches[0];mh = cast(Any, master[j]).header
            if mh.get('CCDSUM') != h.get('CCDSUM') or mh.get('CCDSEC') != h.get('CCDSEC'):
                raise ValueError(f'{kind}: binning/CCD section mismatch')
            a = np.asarray(cast(Any, master[j]).data, dtype=float)
            if 'DATASEC' in mh:
                a = a[section(mh['DATASEC'], a.shape)]
            expected = source[i].data[section(h['DATASEC'], source[i].data.shape)].shape
            if a.shape != expected:
                raise ValueError(f'{kind}: data shape mismatch')
            unit = _unit(mh) or _unit(ph)
            if kind == 'bias':
                if not ('OVERSCAN' in mh or 'SUBOVER' in ph or 'OVERSUB' in ph or 'T3CAL' in ph):
                    raise ValueError('bias: master must already be overscan-subtracted')
                if unit not in ('adu', 'electron', 'electrons'):
                    raise ValueError('bias: explicit ADU/electron units required')
            elif unit not in ('1', 'dimensionless') and 'NORMLIZE' not in ph:
                raise ValueError('flat: explicit dimensionless normalized master required')
            var = None;dq = np.zeros(a.shape, dtype=np.uint16)
            for role in ('VAR', 'DQ'):
                candidates = [e for e in cast(list[Any], list(master)) if str(e.header.get('EXTNAME', '')).upper() == role
                              and e.header.get('EXTVER') == mh.get('EXTVER', j)]
                if len(candidates) > 1:
                    raise ValueError(f'{kind}: ambiguous {role}')
                if candidates:
                    extra = np.asarray(candidates[0].data)
                    if 'DATASEC' in candidates[0].header:
                        extra = extra[section(candidates[0].header['DATASEC'], extra.shape)]
                    if extra.shape != a.shape:
                        raise ValueError(f'{kind}: {role} shape mismatch')
                    if role == 'VAR':
                        var = np.array(extra, dtype=float, copy=True)
                    else:
                        dq = np.asarray(extra != 0, dtype=np.uint16) * CAL_BAD
            result[i] = (a.copy(), var, dq, unit)
        return result, {'name': p.name, 'sha256': checksum}


def _overscan(raw, header):
    ys, xs = section(header['DATASEC'], raw.shape)
    by, bx = section(header['BIASSEC'], raw.shape)
    if by.start > ys.start or by.stop < ys.stop or not (bx.stop <= xs.start or bx.start >= xs.stop):
        raise ValueError('GMOS requires a separate serial overscan covering science rows')
    # Exclude four columns next to the illuminated region and the outermost one.
    start, stop = (bx.start+1, bx.stop-4) if bx.stop <= xs.start else (bx.start+4, bx.stop-1)
    if stop-start < 8:
        raise ValueError('Insufficient uncontaminated GMOS overscan columns')
    samples = np.array(raw[ys, start:stop], dtype=float, copy=True)
    samples[~np.isfinite(samples)] = np.nan
    for _ in range(3):
        median = np.nanmedian(samples, axis=1)
        mad = 1.4826 * np.nanmedian(abs(samples-median[:, None]), axis=1)
        samples[abs(samples-median[:, None]) > 5*np.maximum(mad[:, None], 1)] = np.nan
    count = np.sum(np.isfinite(samples), axis=1)
    bad = count < 8
    mean = np.nanmean(samples, axis=1)
    uncertainty = np.nanvar(samples, axis=1, ddof=1) / np.maximum(count, 1)
    mean[bad] = np.nan;uncertainty[bad] = np.nan
    return raw[ys, xs].astype(float)-mean[:, None], uncertainty[:, None], bad, float(np.nanmedian(mean))


def prepare(hdul: fits.HDUList, masters: masters_t = masters_t()) -> fits.HDUList:
    """Return an independent prepared HDUList, or leave non-raw data untouched.

    An unrecognised raw configuration fails explicitly rather than guessing gain.
    Existing external reductions are preserved; their missing steps stay unknown.
    """
    primary = cast(Any, hdul[0]).header
    if not str(primary.get('INSTRUME', '')).upper().startswith('GMOS'):
        if masters.bias or masters.flat:
            raise ValueError('Calibration requires GMOS data')
        return hdul
    indices = _indices(hdul)
    processed = 'T3CAL' in primary or any(k in primary for k in _PROCESSED)
    processed |= any('OVERSCAN' in cast(Any, hdul[i]).header or _unit(cast(Any, hdul[i]).header) in ('electron', 'electrons', 'electron/s', 'electrons/s') for i in indices)
    if processed:
        if masters.bias or masters.flat:
            raise ValueError('Already processed input: select the original raw FITS to apply masters')
        return hdul
    raw = bool(indices) and all('BIASSEC' in cast(Any, hdul[i]).header and 'AMPNAME' in cast(Any, hdul[i]).header for i in indices)
    if not raw:
        if masters.bias or masters.flat:
            raise ValueError('Raw amplifier/overscan metadata required')
        return hdul
    if any(_unit(cast(Any, hdul[i]).header) not in ('', 'adu') for i in indices):
        raise ValueError('Raw GMOS requires ADU samples, not rates or unknown signal units')
    if any(str(h.header.get('EXTNAME', '')).upper() in ('VAR', 'ERR', 'DQ') for h in cast(list[Any], hdul)):
        raise ValueError('Ambiguous raw GMOS with existing VAR/ERR/DQ; verify processing history')
    biases, bias_origin = _master(masters.bias, 'bias', hdul, indices)
    flats, flat_origin = _master(masters.flat, 'flat', hdul, indices)
    if flats and not biases:
        raise ValueError('A master bias is required before applying a flat')
    output = fits.HDUList([h.copy() for h in hdul])
    records = [];variance_complete = True
    for ordinal, i in enumerate(indices):
        checkpoint('Calibrating GMOS amplifiers', ordinal, len(indices))
        h = cast(Any, hdul[i]);header = h.header;raw_data = np.asarray(h.data)
        constants = amplifier(primary, header)
        sci, overvar, badrows, overlevel = _overscan(raw_data, header)
        ys, xs = section(header['DATASEC'], raw_data.shape)
        raw_science = raw_data[ys, xs]
        dq = np.zeros(sci.shape, dtype=np.uint16)
        dq[~np.isfinite(raw_science)] |= BAD
        dq[badrows, :] |= OVER_BAD
        bins = [int(v) for v in str(header['CCDSUM']).split()]
        # Only confirmed ADC-limited branch; no invented well-depth threshold.
        adc_known = len(bins) == 2 and bins[0]*bins[1] > 2
        dq[raw_science >= 65535] |= SATURATED
        biasvar = np.zeros(sci.shape)
        if i in biases:
            bias, bv, bdq, unit = biases[i]
            factor = constants.gain if unit == 'adu' else 1.
            sci -= bias * factor/constants.gain
            dq |= bdq
            if bv is None:
                variance_complete = False
            else:
                biasvar = bv*factor**2
                dq[~np.isfinite(bv) | (bv < 0)] |= CAL_BAD
        sci *= constants.gain
        variance = constants.read_noise**2 + np.maximum(sci, 0) + overvar*constants.gain**2 + biasvar
        if i in flats:
            flat, fv, fdq, _ = flats[i]
            good = np.isfinite(flat) & (flat > 0)
            dq |= fdq;dq[~good] |= CAL_BAD
            safe = np.where(good, flat, np.nan)
            if fv is None:
                variance_complete = False
            else:
                variance += sci**2 * fv/safe**2
                dq[~np.isfinite(fv) | (fv < 0)] |= CAL_BAD
            sci /= safe;variance /= safe**2
        dq[~np.isfinite(sci) | ~np.isfinite(variance) | (variance < 0)] |= BAD
        # Keep the original extension coordinates for WCS; builder trims DATASEC.
        data = np.full(raw_data.shape, np.nan);data[ys, xs] = sci
        cast(Any, output[i]).data = data
        oh = cast(Any, output[i]).header
        oh['EXTNAME'] = 'SCI';oh['EXTVER'] = i;oh['BUNIT'] = 'electron';oh['GAIN'] = 1.
        oh['OVERSCAN'] = overlevel;oh['T3GAIN'] = constants.gain
        oh['RDNOISE'] = constants.read_noise
        for role, values, fill, dtype in (('VAR', variance, np.nan, float), ('DQ', dq, BAD, np.uint16)):
            a = np.full(raw_data.shape, fill, dtype=dtype);a[ys, xs] = values
            extra = oh.copy();extra['EXTNAME'] = role
            extra['BUNIT'] = 'electron2' if role == 'VAR' else '1'
            output.append(fits.ImageHDU(a, header=extra))
        records.append({'source_hdu': i, 'amplifier': str(header['AMPNAME']),
                        'ccd': str(header.get('CCDNAME', '')), 'gain': constants.gain,
                        'read_noise': constants.read_noise, 'origin': constants.origin,
                        'overscan_median_adu': overlevel, 'saturation': 'adc_complete' if adc_known else 'adc_only'})
    steps = [{'name': name, 'status': status, 'origin': origin} for name, status, origin in (
        ('overscan', 'applied', 'row-wise clipped mean; serial BIASSEC'),
        ('gain', 'applied', 'dated DRAGONS amplifier tables'),
        ('bias', 'applied' if biases else 'not_applied', bias_origin or 'No master bias supplied'),
        ('flat', 'applied' if flats else 'not_applied', flat_origin or 'No master flat supplied'),
        ('fringe', 'not_applied', 'Not performed'), ('qe', 'not_applied', 'Not performed'))]
    report = {'schema': 1, 'pipeline': PIPELINE, 'unit': 'electron', 'resampled': False,
              'status': 'bias_flat_corrected' if biases and flats else 'partial',
              'variance': 'estimated' if variance_complete else 'estimated_without_master_uncertainty',
              'steps': steps, 'amplifiers': records,
              'dq_bits': {'bad': BAD, 'saturated_adc': SATURATED, 'calibration_bad': CAL_BAD, 'overscan_bad': OVER_BAD}}
    cast(Any, output[0]).header['T3CAL'] = PIPELINE
    cast(Any, output[0]).header['T3PROV'] = json.dumps(report, separators=(',', ':'), allow_nan=False)
    return output


def validate_layer_preparation(layer):
    metadata = getattr(layer, 'metadata', {}) or {}
    if metadata.get('fits_gmos_assembled') and metadata.get('fits_reader_pipeline') != PIPELINE:
        raise ValueError("This layer uses an earlier FITS preparation. Reopen the source FITS as a new layer before recomputing PSF/MFSR. Saved images remain unchanged.")
