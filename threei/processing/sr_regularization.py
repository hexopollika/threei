"""Target-centred spatial gradient penalty, in native pixel coordinates."""
from __future__ import annotations
from dataclasses import dataclass
from typing import TYPE_CHECKING
import numpy as np
from scipy.sparse import coo_matrix, csr_matrix
if TYPE_CHECKING:
    from threei.processing.target_superres import SRParams

@dataclass(frozen=True)
class model_t:
    node: np.ndarray
    report: dict

    def apply(self, image: np.ndarray) -> np.ndarray:
        out = np.zeros_like(image)
        dy = np.diff(image, axis=0)*(self.node[:-1]+self.node[1:])/2
        dx = np.diff(image, axis=1)*(self.node[:, :-1]+self.node[:, 1:])/2
        out[:-1] -= dy
        out[1:] += dy
        out[:, :-1] -= dx
        out[:, 1:] += dx
        return out

    def matrix(self) -> csr_matrix:
        ids = np.arange(self.node.size).reshape(self.node.shape)
        a = np.concatenate((ids[:-1].ravel(), ids[:, :-1].ravel()))
        b = np.concatenate((ids[1:].ravel(), ids[:, 1:].ravel()))
        weights = np.concatenate((((self.node[:-1]+self.node[1:])/2).ravel(),
                                  ((self.node[:, :-1]+self.node[:, 1:])/2).ravel()))
        return coo_matrix((np.concatenate((weights, weights, -weights, -weights)),
                           (np.concatenate((a, b, a, b)), np.concatenate((a, b, b, a)))),
                          shape=(ids.size, ids.size)).tocsr()


def create(params: SRParams, shape: tuple[int, int], target_yx: tuple[float, float]) -> model_t | None:
    if type(params.psf_spatial) is not bool:
        raise ValueError('Spatial regularization switch must be boolean')
    if not params.psf_spatial:
        return None
    if params.mode not in ('single_band_psf', 'multi_band'):
        raise ValueError('Spatial regularization requires a PSF reconstruction mode')
    values = (params.psf_regularization, params.psf_background_regularization,
              params.psf_protected_radius, params.psf_transition_width, *target_yx)
    if not np.isfinite(values).all():
        raise ValueError('Spatial regularization parameters and target centre must be finite')
    if (params.psf_regularization <= 0 or params.psf_background_regularization < params.psf_regularization
            or params.psf_protected_radius < 0 or params.psf_transition_width <= 0 or params.scale < 1):
        raise ValueError('Spatial regularization needs positive core λ, background λ ≥ core λ, radius ≥ 0 and transition > 0')
    y, x = np.indices(shape)
    radius = np.hypot(y-target_yx[0], x-target_yx[1])/params.scale
    t = np.clip((radius-params.psf_protected_radius)/params.psf_transition_width, 0, 1)
    smooth = t**3*(10-15*t+6*t*t)
    node = params.psf_regularization+(params.psf_background_regularization-params.psf_regularization)*smooth
    report = dict(algorithm='target_spatial_gradient_v1', core_lambda=params.psf_regularization,
                  background_lambda=params.psf_background_regularization,
                  protected_radius=params.psf_protected_radius, transition_width=params.psf_transition_width,
                  transition='quintic smoothstep', radius_unit='native pixels',
                  target_yx=list(target_yx), scale=params.scale,
                  edge_lambda='arithmetic mean of adjacent node values',
                  objective='D transpose Lambda_edge D', experimental=True)
    return model_t(node, report)
