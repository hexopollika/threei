"""Exact weighted data diagonal and a symmetric, deterministic AMG V-cycle."""
from typing import TYPE_CHECKING

import numpy as np
from scipy.signal import fftconvolve
from scipy.sparse import csr_matrix, diags, eye, kron
from scipy.sparse.linalg import LinearOperator

from threei.operation import checkpoint
from threei.processing.sr_psf_operator import operator_t

if TYPE_CHECKING:
    from threei.processing.sr_psf_solver import solver_t


def data_diagonal(operator: operator_t, weight: np.ndarray) -> np.ndarray:
    """Include cross terms of fine pixels sharing an interpolation column."""
    checkpoint()
    interpolation = operator.interpolation.tocsc()
    interpolation.sort_indices()
    counts = np.diff(interpolation.indptr).astype(np.int64)
    if counts.max(initial=0) > 32 or np.sum(counts*(counts+1)//2) > 8_000_000:
        raise ValueError('PSF preconditioner exceeds the interpolation budget; reduce ROI or scale')
    size = int(np.prod(operator.shape))
    columns = np.arange(size)
    fine = np.zeros(operator.fine_shape)
    fine[::operator.scale, ::operator.scale] = weight
    width = operator.fine_shape[1]
    kernel = operator.kernel
    kh, kw = kernel.shape
    result = np.zeros(size)
    for a in range(int(counts.max(initial=0))):
        for b in range(a, int(counts.max(initial=0))):
            checkpoint()
            col = columns[counts > b]
            ia, ib = interpolation.indptr[col]+a, interpolation.indptr[col]+b
            ra, rb = interpolation.indices[ia], interpolation.indices[ib]
            # Preserve lexicographic (dy, dx) order without sorting structured rows.
            stride = 2*width-1
            offsets = (rb//width-ra//width).astype(np.int64)*stride + rb % width-ra % width + width-1
            for offset in np.unique(offsets):
                dy, dx = divmod(int(offset), stride)
                dx -= width-1
                checkpoint()
                if abs(dy) >= kh or abs(dx) >= kw:
                    continue
                # Keep only one convolution field alive; no offset-sized cache.
                shifted = np.zeros_like(kernel)
                if abs(dy) < kh and abs(dx) < kw:
                    y0, y1 = max(0, dy), min(kh, kh+dy)
                    x0, x1 = max(0, dx), min(kw, kw+dx)
                    shifted[y0:y1, x0:x1] = kernel[y0-dy:y1-dy, x0-dx:x1-dx]
                covariance = fftconvolve(fine, (kernel*shifted)[::-1, ::-1], mode='same').ravel()
                selected = offsets == offset
                result[col[selected]] += ((1 if a == b else 2)
                    * interpolation.data[ia[selected]] * interpolation.data[ib[selected]]
                    * covariance[ra[selected]])
    checkpoint()
    if not np.isfinite(result).all() or result.min(initial=0) < -1e-10:
        raise ValueError('Invalid PSF preconditioner diagonal')
    return np.maximum(result, 0.)


def regularizer(shape: tuple[int, int]) -> csr_matrix:
    def line(n):
        if n == 1:
            return csr_matrix((1, 1))
        degree = np.full(n, 2.)
        degree[0] -= 1
        degree[-1] -= 1
        edges = -np.ones(n-1)
        return (diags(degree, format='csr') + diags(edges, -1, format='csr')
                + diags(edges, 1, format='csr'))
    h, w = shape
    return csr_matrix(kron(line(h), eye(w), format='csr') + kron(eye(h), line(w), format='csr'))


def create(solver: 'solver_t') -> LinearOperator:
    diagonal = solver.data.diagonal
    if diagonal is None:
        diagonal = np.zeros(int(np.prod(solver.shape)))
        for index, item in enumerate(solver.observations):
            checkpoint('Preparing PSF diagonal…', index, len(solver.observations), 'frames')
            diagonal += data_diagonal(item.operator, item.weight)
    checkpoint('Preparing PSF multigrid…')
    penalty = solver.regularization*regularizer(solver.shape) if solver.spatial is None else solver.spatial.matrix()
    matrix = diags(diagonal/solver.normalization, format='csr') + penalty
    return from_matrix(matrix)


def from_matrix(matrix: csr_matrix) -> LinearOperator:
    try:
        from pyamg import smoothed_aggregation_solver
    except ImportError as error:
        raise ValueError('CG + PyAMG requires pyamg; install the project environment or explicitly select CG') from error
    # Local Jacobi weights avoid PyAMG's random spectral-radius initial guess.
    # No global RNG mutation or adaptive inner solve; pre/post sweeps are symmetric.
    hierarchy = smoothed_aggregation_solver(
        matrix, B=np.ones((matrix.shape[0], 1)), symmetry='symmetric',
        strength='symmetric', aggregate='standard',
        smooth=('jacobi', {'omega': 4/3, 'weighting': 'local'}),
        presmoother=('gauss_seidel', {'sweep': 'symmetric', 'iterations': 1}),
        postsmoother=('gauss_seidel', {'sweep': 'symmetric', 'iterations': 1}),
        max_levels=10, max_coarse=10, coarse_solver='cholesky', keep=False)
    checkpoint()
    inverse = hierarchy.aspreconditioner(cycle='V')
    inverse.matvec(np.ones(matrix.shape[0]))  # Prepare the lazy coarse factor in this stage.
    checkpoint()
    return inverse
