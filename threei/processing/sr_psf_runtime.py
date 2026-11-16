"""One bounded, window-owned preparation for repeated PSF reconstructions."""
from dataclasses import dataclass
from hashlib import sha256
from threading import Lock
from typing import TYPE_CHECKING

import numpy as np

from threei.operation import checkpoint
from threei.processing.sr_psf_operator import validate_kernel
from threei.processing.sr_psf_solver import observation_t, data_t

if TYPE_CHECKING:
    from threei.processing.target_superres import sr_execution_cache_t


@dataclass(frozen=True)
class region_t:
    bounds_xy: tuple[int, int, int, int]
    center_yx: tuple[float, float]


@dataclass(frozen=True)
class preparation_t:
    observations: tuple[observation_t, ...]
    regions: tuple[region_t, ...]
    data: data_t

    def arrays(self) -> tuple[np.ndarray, ...]:
        return _arrays(self.observations, (self.data,))


@dataclass(frozen=True)
class multiband_preparation_t:
    observations: tuple[observation_t, ...]
    regions: tuple[region_t, ...]
    data: tuple[data_t, ...]

    def arrays(self) -> tuple[np.ndarray, ...]:
        return _arrays(self.observations, self.data)


def _arrays(observations: tuple[observation_t, ...], data: tuple[data_t, ...]) -> tuple[np.ndarray, ...]:
    arrays = []
    for item in data:
        arrays.extend((item.sensitivity, item.rhs))
        if item.diagonal is not None:
            arrays.append(item.diagonal)
    for item in observations:
        matrix = item.operator.interpolation
        convolution = item.operator.convolution
        arrays.extend((item.science, item.weight, item.operator.kernel,
                       convolution.forward, convolution.backward,
                       matrix.data, matrix.indices, matrix.indptr))
    return tuple(arrays)


def regions(cache: 'sr_execution_cache_t') -> tuple[region_t, ...]:
    result = []
    fine_points = 0
    for index, frame in enumerate(cache.frames):
        checkpoint()
        if frame.psf is None:
            raise ValueError(f'Frame {index+1}: target PSF is missing')
        validate_kernel(frame.psf)
        height, width = frame.sci_image.shape
        if cache.output_footprint.roi_radius_lr is None:
            x0, x1, y0, y1 = 0, width-1, 0, height-1
        else:
            radius = cache.roi_radius
            x0, x1 = max(0, int(np.floor(frame.x_center-radius))), min(width-1, int(np.ceil(frame.x_center+radius)))
            y0, y1 = max(0, int(np.floor(frame.y_center-radius))), min(height-1, int(np.ceil(frame.y_center+radius)))
        if x1 < x0 or y1 < y0:
            raise ValueError(f'Frame {index+1}: target ROI is outside the source')
        fine_points += ((y1-y0)*cache.scale+1)*((x1-x0)*cache.scale+1)
        if fine_points > 16_000_000:
            raise ValueError('PSF operator exceeds the memory budget; reduce ROI or scale')
        result.append(region_t((x0, x1, y0, y1), (frame.y_center, frame.x_center)))
    return tuple(result)


def key(cache: 'sr_execution_cache_t', regions: tuple[region_t, ...]) -> bytes:
    """Hash exact consumed pixels and all projection inputs, including distortions."""
    digest = sha256()

    def value(raw: bytes):
        digest.update(len(raw).to_bytes(8, 'little'))
        digest.update(raw)

    def array(raw: np.ndarray):
        value(repr((raw.shape, raw.dtype.str)).encode())
        # Bound temporary contiguous copies and retain cancellation checkpoints.
        for row in raw:
            checkpoint()
            value(np.ascontiguousarray(row).tobytes())

    def wcs(raw):
        with raw.to_fits(relax=True) as hdus:
            for hdu in hdus:
                value(hdu.header.tostring().encode())
                if hdu.data is not None:
                    array(hdu.data)

    value(repr((cache.output_footprint, cache.scale, cache.roi_radius)).encode())
    wcs(cache.ref_wcs)
    for frame, region in zip(cache.frames, regions, strict=True):
        checkpoint('Checking PSF preparation…')
        value(repr((region, frame.sci_image.shape, frame.metadata, frame.source_geometry)).encode())
        wcs(frame.wcs.celestial)
        x0, x1, y0, y1 = region.bounds_xy
        array(np.asarray(frame.sci_image[y0:y1+1, x0:x1+1]))
        value(b'uniform' if frame.weight is None else b'weighted')
        if frame.weight is not None:
            array(np.asarray(frame.weight[y0:y1+1, x0:x1+1]))
        assert frame.psf is not None  # regions() validated every input.
        array(np.asarray(frame.psf.kernel))
    return digest.digest()


class store_t:
    def __init__(self, max_bytes: int = 256*1024*1024):
        if max_bytes < 0:
            raise ValueError('PSF cache budget must be nonnegative')
        self.max_bytes = max_bytes
        self._key: bytes | None = None
        self._value: preparation_t | multiband_preparation_t | None = None
        self._generation = 0
        self._lock = Lock()

    @property
    def generation(self) -> int:
        with self._lock:
            return self._generation

    @property
    def retained_bytes(self) -> int:
        with self._lock:
            return 0 if self._value is None else sum(a.nbytes for a in self._value.arrays())

    def get(self, key: bytes) -> preparation_t | multiband_preparation_t | None:
        with self._lock:
            return self._value if key == self._key else None

    def put(self, key: bytes, value: preparation_t | multiband_preparation_t, generation: int):
        checkpoint()
        arrays = value.arrays()
        fits = sum(a.nbytes for a in arrays) <= self.max_bytes
        with self._lock:
            if generation != self._generation:
                return
            if fits:
                for array in arrays:
                    array.setflags(write=False)
                self._key, self._value = key, value
            else:
                self._key, self._value = None, None

    def clear(self):
        with self._lock:
            self._generation += 1
            self._key, self._value = None, None

    def dispose(self):
        self.clear()
