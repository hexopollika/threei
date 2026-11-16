"""Dated GMOS amplifier constants. Tables: AURA/DRAGONS; see DRAGONS_LICENSE.txt."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from functools import lru_cache
import json
from pathlib import Path


@dataclass(frozen=True)
class amplifier_t:
    gain: float
    read_noise: float
    origin: str


@lru_cache(maxsize=1)
def _tables():
    return json.loads(Path(__file__).with_name('gmos_detector_tables.json').read_text(encoding='utf-8'))


def amplifier(primary, header) -> amplifier_t:
    """Never treat a raw GMOS GAIN setting as an accurate conversion factor."""
    observed = date.fromisoformat(str(primary.get('DATE-OBS', ''))[:10])
    suffix = next((suffix for start, suffix in (
        (date(2023, 12, 14), ''), (date(2017, 2, 24), 'Before20231214'),
        (date(2015, 8, 26), 'Before20170224'), (date(2006, 8, 31), 'Before20150826'),
        (date.min, 'Before20060831')) if observed >= start), '')
    detector = str(primary.get('DETECTOR', ''))
    if not detector:
        raise ValueError('GMOS detector identity is missing')
    hamamatsu = 'Ham' in detector or str(header.get('CCDNAME', '')).startswith('BI')
    speed = 'slow' if float(primary['AMPINTEG']) > (8000 if hamamatsu else 2000) else 'fast'
    setting = 'low' if float(header['GAIN']) < 3 else 'high'
    key = [speed, setting, str(header['AMPNAME'])]
    data = _tables()
    def value(name):
        found = [float(row[3]) for row in data['tables'][name + suffix] if row[:3] == key]
        if len(found) != 1 or found[0] <= 0:
            raise ValueError(f'No reliable GMOS {name} for {key}')
        return found[0]
    return amplifier_t(value('gmosampsGain'), value('gmosampsRdnoise'),
                       f"DRAGONS {data['commit']}; {suffix or '2023-12-14+'}; {key}")
