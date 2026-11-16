"""Discrete effective-PSF model with an exact matrix transpose.

The native, pixel-integrated kernel is linearly interpolated on the source fine
grid. No additional detector box filter is applied. This is an explicit
approximation to a continuous effective PSF, not recovery of subpixel PSF data.
"""
from dataclasses import dataclass, field

import numpy as np
from scipy.ndimage import map_coordinates
from scipy.fft import next_fast_len, rfftn, irfftn
from scipy.sparse import csr_matrix

from threei.processing.frame_data import sampled_psf_t


def validate_kernel(psf: sampled_psf_t) -> np.ndarray:
    raw = np.asarray(psf.kernel)
    if raw.dtype.kind not in "uif":
        raise ValueError("PSF must contain real numeric values")
    kernel = np.asarray(raw, dtype=float)
    if (kernel.ndim != 2 or not kernel.size or any(n % 2 == 0 for n in kernel.shape)
            or not np.isfinite(kernel).all() or np.any(kernel < 0)
            or not np.isclose(kernel.sum(), 1., rtol=1e-6, atol=1e-12)):
        raise ValueError('PSF must be a finite nonnegative odd 2D kernel with unit sum')
    return kernel


@dataclass(frozen=True)
class _convolution_t:
    axes: tuple[int, ...]
    fft_shape: tuple[int, ...]
    crop: tuple[slice, slice]
    forward: np.ndarray
    backward: np.ndarray

    @classmethod
    def create(cls, shape: tuple[int, int], kernel: np.ndarray) -> '_convolution_t':
        axes = tuple(axis for axis in (0, 1) if shape[axis] != 1 and kernel.shape[axis] != 1)
        fft_shape = tuple(next_fast_len(shape[axis]+kernel.shape[axis]-1, real=True) for axis in axes)
        crop = tuple(slice((kernel.shape[axis]-1)//2, (kernel.shape[axis]-1)//2+shape[axis]) for axis in (0, 1))
        spectra = []
        for value in (kernel, kernel[::-1, ::-1]):
            spectrum = rfftn(value, fft_shape, axes=axes) if axes else value.copy()
            spectrum.setflags(write=False)
            spectra.append(spectrum)
        return cls(axes, fft_shape, (crop[0], crop[1]), *spectra)

    def apply(self, fine: np.ndarray, *, transpose: bool = False) -> np.ndarray:
        spectrum = self.backward if transpose else self.forward
        if self.axes:
            transformed = rfftn(fine, self.fft_shape, axes=self.axes)
            result = irfftn(transformed*spectrum, self.fft_shape, axes=self.axes)
        else:
            result = fine*spectrum
        return result[self.crop].copy()


@dataclass(frozen=True)
class operator_t:
    shape: tuple[int, int]
    fine_shape: tuple[int, int]
    scale: int
    interpolation: csr_matrix
    kernel: np.ndarray
    convolution: _convolution_t = field(init=False, repr=False)

    def __post_init__(self):
        kernel = np.array(self.kernel, dtype=float, copy=True)
        kernel.setflags(write=False)
        object.__setattr__(self, 'kernel', kernel)
        object.__setattr__(self, 'convolution', _convolution_t.create(self.fine_shape, kernel))

    def forward(self, image: np.ndarray) -> np.ndarray:
        fine = (self.interpolation @ image.ravel()).reshape(self.fine_shape)
        return self.convolution.apply(fine)[::self.scale, ::self.scale]

    def adjoint(self, samples: np.ndarray) -> np.ndarray:
        fine = np.zeros(self.fine_shape)
        fine[::self.scale, ::self.scale] = samples
        blurred = self.convolution.apply(fine, transpose=True)
        return (self.interpolation.T @ blurred.ravel()).reshape(self.shape)


def create(shape: tuple[int, int], mapped_xy: tuple[np.ndarray, np.ndarray],
           scale: int, psf: sampled_psf_t) -> operator_t:
    kernel = validate_kernel(psf)
    x, y = mapped_xy
    if x.shape != y.shape or x.ndim != 2 or scale < 1:
        raise ValueError('Invalid PSF sampling grid')
    h, w = shape
    valid = np.isfinite(x) & np.isfinite(y) & (x >= 0) & (y >= 0) & (x <= w-1) & (y <= h-1)
    xx = np.where(valid, x, 0).ravel()
    yy = np.where(valid, y, 0).ravel()
    x0, y0 = np.floor(xx).astype(int), np.floor(yy).astype(int)
    fx, fy = xx-x0, yy-y0
    rows, columns, values = [], [], []
    for dx, dy, weight in ((0, 0, (1-fx)*(1-fy)), (1, 0, fx*(1-fy)),
                            (0, 1, (1-fx)*fy), (1, 1, fx*fy)):
        index = np.minimum(y0+dy, h-1)*w + np.minimum(x0+dx, w-1)
        rows.append(np.arange(x.size))
        columns.append(index)
        values.append(weight*valid.ravel())
    matrix = csr_matrix((np.concatenate(values), (np.concatenate(rows), np.concatenate(columns))),
                        shape=(x.size, h*w))
    matrix.eliminate_zeros()
    ky, kx = kernel.shape
    gy, gx = np.mgrid[0:(ky-1)*scale+1, 0:(kx-1)*scale+1] / float(scale)
    fine_kernel = map_coordinates(kernel, [gy, gx], order=1, mode='constant', cval=0., prefilter=False)
    fine_kernel /= fine_kernel.sum()
    return operator_t(shape, x.shape, scale, matrix, fine_kernel)
