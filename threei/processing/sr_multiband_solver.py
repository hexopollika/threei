"""Fixed spectral subspace with soft per-band deviations on a common grid."""
from dataclasses import dataclass

import numpy as np
from scipy.sparse.linalg import LinearOperator, cg

from threei.operation import checkpoint
from threei.processing.sr_psf_solver import solver_t


@dataclass(frozen=True)
class basis_t:
    scales: np.ndarray
    weights: np.ndarray
    eigenvalues: np.ndarray
    support_pixels: int


def estimate(images: np.ndarray, support: np.ndarray, components: int) -> basis_t:
    """Estimate an orthonormal basis from independent scenes, on shared coverage."""
    if components not in (1, 2) or components >= len(images):
        raise ValueError('Multi-band needs one or two components, fewer than filters')
    count = int(np.count_nonzero(support))
    if count < 16:
        raise ValueError('Multi-band has fewer than 16 jointly covered output pixels')
    samples = images[:, support]
    scales = np.sqrt(np.mean(samples**2, axis=1))
    if not np.isfinite(scales).all() or np.any(scales <= 0):
        raise ValueError('Multi-band cannot estimate a spectral basis from empty bands')
    samples = samples / scales[:, None]
    checkpoint()
    eigenvalues, vectors = np.linalg.eigh(samples @ samples.T / count)
    order = np.argsort(eigenvalues)[::-1]
    eigenvalues, weights = eigenvalues[order], vectors[:, order[:components]]
    if eigenvalues[components-1] <= eigenvalues[0]*1e-10:
        raise ValueError('Requested spectral components are not supported by the independent scenes')
    for column in weights.T:
        if column[np.argmax(np.abs(column))] < 0:
            column *= -1
    return basis_t(scales, weights, eigenvalues, count)


class solver_t_joint:
    def __init__(self, solvers: tuple[solver_t, ...], basis: basis_t, link: float):
        if not np.isfinite(link) or link < 0:
            raise ValueError('Multi-band link must be finite and nonnegative')
        self.solvers = solvers
        self.basis = basis
        self.link = link
        self.shape = (len(solvers), *solvers[0].shape)
        self.iterations = 0

    def deviation(self, images: np.ndarray) -> np.ndarray:
        flat = images.reshape(len(images), -1)
        return (flat-self.basis.weights @ (self.basis.weights.T @ flat)).reshape(self.shape)

    def normal(self, vector: np.ndarray) -> np.ndarray:
        images = vector.reshape(self.shape)
        result = np.stack([solver.normal(image.ravel()).reshape(solver.shape)
                           for solver, image in zip(self.solvers, images, strict=True)])
        return (result+self.link*self.deviation(images)).ravel()

    def progress(self, _vector):
        self.iterations += 1
        checkpoint('Multi-band reconstruction…', self.iterations, self.maximum_iterations, 'iterations')

    def solve(self, independent: np.ndarray, iterations: int, method: str):
        if method not in ('cg', 'amg') or iterations < 1:
            raise ValueError('Invalid Multi-band solver or iteration limit')
        self.maximum_iterations = iterations
        rhs = np.stack([solver.data.rhs/scale for solver, scale in
                        zip(self.solvers, self.basis.scales, strict=True)])
        normal = LinearOperator((rhs.size, rhs.size), matvec=self.normal, dtype=np.float64)
        preconditioner = None
        if method == 'amg':
            from threei.processing.sr_multiband_preconditioner import create
            preconditioner = create(self.solvers, self.basis, self.link)
        checkpoint('Multi-band reconstruction…', 0, iterations, 'iterations')
        solution, info = cg(normal, rhs.ravel(), x0=(independent/self.basis.scales[:, None, None]).ravel(),
                            rtol=1e-8, atol=0., maxiter=iterations, callback=self.progress, M=preconditioner)
        if info < 0 or not np.isfinite(solution).all():
            raise ValueError('Multi-band reconstruction failed numerically')
        rhs_norm = float(np.linalg.norm(rhs))
        residual = float(np.linalg.norm(normal @ solution-rhs.ravel()))
        relative = residual/rhs_norm if rhs_norm else residual
        return solution.reshape(self.shape)*self.basis.scales[:, None, None], {
            'iterations': self.iterations, 'converged': info == 0 and relative <= 1.01e-8,
            'normal_relative_residual': relative, 'tolerance': 1e-8,
        }
