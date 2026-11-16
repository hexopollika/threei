"""Symmetric AMG in shared/deviation spectral coordinates of the joint objective."""
from __future__ import annotations
from typing import TYPE_CHECKING

import numpy as np
from scipy.sparse import diags
from scipy.sparse.linalg import LinearOperator

from threei.operation import checkpoint
from threei.processing.sr_psf_solver import solver_t
from threei.processing.sr_psf_preconditioner import from_matrix, regularizer, data_diagonal
if TYPE_CHECKING:
    from threei.processing.sr_multiband_solver import basis_t


def create(solvers: tuple[solver_t, ...], basis: basis_t, link: float) -> LinearOperator:
    # A complete orthogonal basis retains unpenalized shared modes. Only the
    # orthogonal deviations get the positive link shift; no artificial shift
    # is added to the common modes of the numerical preconditioner.
    rotation, _ = np.linalg.qr(basis.weights, mode='complete')
    count = len(solvers)
    shape = solvers[0].shape
    diagonals = []
    for solver in solvers:
        diagonal = solver.data.diagonal
        if diagonal is None:
            diagonal = sum((data_diagonal(item.operator, item.weight) for item in solver.observations),
                           np.zeros(int(np.prod(shape))))
        diagonals.append(diagonal/solver.normalization)
    diagonals = np.stack(diagonals)
    first = solvers[0]
    laplacian = first.regularization*regularizer(shape) if first.spatial is None else first.spatial.matrix()
    blocks = []
    for column in range(count):
        checkpoint('Preparing spectral multigrid…', column, count, 'components')
        diagonal = np.sum(rotation[:, column, None]**2*diagonals, axis=0)
        shift = 0. if column < basis.weights.shape[1] else link
        blocks.append(from_matrix(diags(diagonal+shift, format='csr')+laplacian))
    def precondition(vector):
        checkpoint()
        spectral = rotation.T @ vector.reshape(count, -1)
        solved = np.stack([block @ row for block, row in zip(blocks, spectral, strict=True)])
        return (rotation @ solved).ravel()
    size = count*int(np.prod(shape))
    return LinearOperator((size, size), matvec=precondition, dtype=np.float64)
