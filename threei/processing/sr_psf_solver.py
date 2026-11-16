"""Weighted least squares with gradient regularization and cancellation."""
from dataclasses import dataclass
from typing import TypedDict, NotRequired

import numpy as np
from scipy.sparse.linalg import LinearOperator, cg

from threei.operation import checkpoint
from threei.processing.sr_psf_operator import operator_t
from threei.processing.sr_regularization import model_t


class report_t(TypedDict):
    algorithm: str
    iterations: int
    converged: bool
    weighted_residual: float
    regularization: float
    kernel_interpolation: str
    weight_kind: str
    normal_relative_residual: float
    tolerance: float
    solver: str
    spatial_regularization: NotRequired[dict]


@dataclass(frozen=True)
class observation_t:
    operator: operator_t
    science: np.ndarray
    weight: np.ndarray


@dataclass(frozen=True)
class data_t:
    sensitivity: np.ndarray
    normalization: float
    rhs: np.ndarray
    diagonal: np.ndarray | None = None


def prepare(observations: tuple[observation_t, ...], with_diagonal: bool = False) -> data_t:
    shape = observations[0].operator.shape
    sensitivity = sum((item.operator.adjoint(item.weight) for item in observations), np.zeros(shape))
    normalization = float(np.max(sensitivity))
    if not np.isfinite(normalization) or normalization <= 0:
        raise ValueError('PSF reconstruction has no usable samples')
    checkpoint()
    rhs = sum((item.operator.adjoint(item.weight*item.science) for item in observations),
              np.zeros(shape))/normalization
    diagonal = None
    if with_diagonal:
        from threei.processing.sr_psf_preconditioner import data_diagonal
        diagonal = np.zeros(int(np.prod(shape)))
        for index, item in enumerate(observations):
            checkpoint('Preparing PSF diagonal…', index, len(observations), 'frames')
            diagonal += data_diagonal(item.operator, item.weight)
    return data_t(sensitivity, normalization, rhs, diagonal)


def laplacian(image: np.ndarray) -> np.ndarray:
    result = np.zeros_like(image)
    for axis in (0, 1):
        difference = np.diff(image, axis=axis)
        low = [slice(None), slice(None)]
        high = [slice(None), slice(None)]
        low[axis], high[axis] = slice(None, -1), slice(1, None)
        result[tuple(low)] -= difference
        result[tuple(high)] += difference
    return result


class solver_t:
    def __init__(self, observations: tuple[observation_t, ...], regularization: float,
                 data: data_t | None = None, spatial: model_t | None = None):
        self.observations = observations
        self.shape = observations[0].operator.shape
        self.regularization = regularization
        self.spatial = spatial
        self.data = prepare(observations) if data is None else data
        self.sensitivity = self.data.sensitivity
        self.normalization = self.data.normalization
        self.iterations = 0

    def normal(self, vector: np.ndarray) -> np.ndarray:
        image = vector.reshape(self.shape)
        result = np.zeros(self.shape)
        for item in self.observations:
            checkpoint()
            result += item.operator.adjoint(item.weight * item.operator.forward(image))
        penalty = self.regularization*laplacian(image) if self.spatial is None else self.spatial.apply(image)
        return (result/self.normalization + penalty).ravel()

    def progress(self, _vector):
        self.iterations += 1
        checkpoint('PSF reconstruction…', self.iterations, self.maximum_iterations, 'iterations')

    def solve(self, iterations: int, method: str = 'cg') -> tuple[np.ndarray, np.ndarray, report_t]:
        if method not in ('cg', 'amg'):
            raise ValueError(f'Unknown PSF solver: {method}')
        if iterations < 1:
            raise ValueError('PSF iterations must be positive')
        self.iterations = 0
        self.maximum_iterations = iterations
        rhs = self.data.rhs
        normal = normal_operator_t(self)
        preconditioner = None
        if method == 'amg':
            from threei.processing.sr_psf_preconditioner import create
            preconditioner = create(self)
        checkpoint('PSF reconstruction…', 0, iterations, 'iterations')
        solution, info = cg(normal, rhs.ravel(), rtol=1e-8, atol=0.,
                            maxiter=iterations, callback=self.progress, M=preconditioner)
        if info < 0 or not np.isfinite(solution).all():
            raise ValueError('PSF reconstruction failed numerically')
        image = solution.reshape(self.shape)
        residual = sum(float(np.sum(item.weight*(item.operator.forward(image)-item.science)**2))
                       for item in self.observations)
        sensitivity = np.maximum(self.sensitivity, 0.)
        rhs_norm = float(np.linalg.norm(rhs))
        residual_norm = float(np.linalg.norm(normal @ solution-rhs.ravel()))
        normal_residual = residual_norm/rhs_norm if rhs_norm else residual_norm
        report: report_t = {'algorithm': 'effective_psf_cg_v1' if method == 'cg' else 'effective_psf_amg_v1', 'iterations': self.iterations,
                  'converged': info == 0, 'weighted_residual': residual,
                  'normal_relative_residual': normal_residual, 'tolerance': 1e-8, 'solver': method,
                  'regularization': self.regularization,
                  'kernel_interpolation': 'linear on source fine grid; no extra pixel integration',
                  'weight_kind': 'adjoint sensitivity, not inverse output variance'}
        if self.spatial is not None:
            report['spatial_regularization'] = dict(self.spatial.report)
            report['algorithm'] = 'effective_psf_spatial_'+method+'_v1'
        return image, sensitivity, report


class normal_operator_t(LinearOperator):
    def __init__(self, solver: solver_t):
        self.solver = solver
        size = int(np.prod(solver.shape))
        super().__init__(dtype=np.dtype(np.float64), shape=(size, size))

    def _matvec(self, vector):
        return self.solver.normal(vector)
