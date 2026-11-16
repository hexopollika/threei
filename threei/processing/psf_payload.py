"""Portable JSON values for the exact effective kernel used by a recipe."""
from dataclasses import asdict

import numpy as np

from threei.processing.frame_data import parameter_origin_t, sampled_psf_t
from threei.processing.sr_psf_operator import validate_kernel


def encode(psf: sampled_psf_t) -> dict:
    kernel = validate_kernel(psf)
    return {'kernel': kernel.tolist(), 'origin': asdict(psf.origin), 'assessment': psf.assessment}


def decode(payload: dict) -> sampled_psf_t:
    if not isinstance(payload, dict) or set(payload) != {'kernel', 'origin', 'assessment'}:
        raise ValueError('Invalid saved PSF')
    origin = payload['origin']
    if (not isinstance(origin, dict) or set(origin) != {'kind', 'description'}
            or origin['kind'] not in ('header', 'estimated', 'manual', 'derived')
            or not isinstance(origin['description'], str) or not isinstance(payload['assessment'], str)):
        raise ValueError('Invalid PSF provenance')
    psf = sampled_psf_t(np.array(payload['kernel'], dtype=float),
                        parameter_origin_t(**origin), payload['assessment'])
    validate_kernel(psf)
    psf.kernel.setflags(write=False)
    return psf
