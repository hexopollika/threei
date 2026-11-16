"""Positive centred elliptical Moffat mixture, integrated over a linear trail."""
from collections import OrderedDict

import numpy as np
from scipy.special import gammaln

from threei.processing.reconstruction.derivatives import unit_derivatives
from threei.processing.reconstruction.trail_cdf import cdf_t


class evaluator_t:
    def __init__(self, size: tuple[int, int], nominal_angle: float):
        self.yy, self.xx = np.indices(size, dtype=float)-(size[0]-1)/2
        oy, ox = np.meshgrid(np.arange(3)/3-1/3, np.arange(3)/3-1/3)
        self.sx = self.xx[None]+ox.ravel()[:, None, None]
        self.sy = self.yy[None]+oy.ravel()[:, None, None]
        self.nominal_angle = nominal_angle
        self._cdf = cdf_t()
        self._cache: OrderedDict[tuple[float, ...], np.ndarray] = OrderedDict()
        self._key: np.ndarray | None = None
        self._unit: np.ndarray | None = None

    def __call__(self, shape: np.ndarray, nuisance: np.ndarray, length: float, angle: float) -> np.ndarray:
        key = np.r_[shape, nuisance[4:6], length, angle]
        cache_key = tuple(float(v) for v in key)
        cached = self._cache.pop(cache_key, None)
        if cached is not None:
            self._unit, self._key = cached, key.copy()
        if self._key is None or not np.array_equal(key, self._key):
            width, beta, ratio, rho = shape[:4]
            # Rotate the contour scale matrix, not the possibly divergent second
            # moment, into the trail frame. The stationary
            # image remains fixed when only the trail angle changes.
            c, s = np.cos(self.nominal_angle-angle), np.sin(self.nominal_angle-angle)
            rotation = np.array([[c, -s], [s, c]])
            scale_matrix = rotation@np.array([[ratio*ratio, rho*ratio], [rho*ratio, 1.]])@rotation.T
            gamma = width*np.sqrt(2*beta)*np.sqrt(scale_matrix[1, 1])
            ratio = np.sqrt(scale_matrix[0, 0]/scale_matrix[1, 1])
            rho = scale_matrix[0, 1]/np.sqrt(scale_matrix[0, 0]*scale_matrix[1, 1])
            conditional = gamma*ratio*np.sqrt(1-rho*rho)
            weight = shape[6] if len(shape) == 7 else .5
            offset = shape[4:6] if len(shape) >= 6 else np.zeros(2)
            self._unit = np.zeros_like(self.xx)
            for fraction, shift in ((weight, 2*(1-weight)*offset), (1-weight, -2*weight*offset)):
                dx, dy = self.sx-nuisance[4]-shift[0], self.sy-nuisance[5]-shift[1]
                cosine, sine = np.cos(angle), np.sin(angle)
                along, across = dx*cosine+dy*sine, -dx*sine+dy*cosine
                a = 1+(across/gamma)**2
                shifted = along-rho*ratio*across
                normalizer = (beta-1)/(np.pi*gamma*conditional)
                if length == 0:
                    core = normalizer*(a+(shifted/conditional)**2)**(-beta)
                else:
                    scale = conditional*np.sqrt(a)
                    integral = np.exp(.5*np.log(np.pi)+gammaln(beta-.5)-gammaln(beta))*scale*a**(-beta)
                    factor = np.sqrt(2*beta-1)/scale
                    core = normalizer*integral/length*self._cdf(2*beta-1, factor*(shifted+length/2),
                               factor*(shifted-length/2))
                self._unit += fraction*core.mean(axis=0)
            self._key = key.copy()
        self._cache[cache_key] = self._unit
        if len(self._cache) > 16:
            self._cache.popitem(last=False)
        return nuisance[0]+nuisance[1]*self.xx+nuisance[2]*self.yy+nuisance[3]*self._unit

    def jacobian(self, shape: np.ndarray, nuisance: np.ndarray, length: float, angle: float,
                 *, refine: bool = False) -> np.ndarray:
        """Image Jacobian: shared shape/motion, then six per-star nuisance columns."""
        count = len(shape)
        shared = count+2 if refine else count
        partials = unit_derivatives(shape, nuisance[4:6], length, angle,
                                    self.nominal_angle, (self.sx, self.sy), self._cdf)
        # Beta also changes the Student-t degrees of freedom. Keep only this
        # derivative numerical, using central differences of the exact renderer.
        step = np.cbrt(np.finfo(float).eps)*max(1., abs(shape[1]))
        plus, minus = shape.copy(), shape.copy()
        plus[1] += step
        minus[1] -= step
        unit_nuisance = np.r_[0., 0., 0., 1., nuisance[4:6]]
        partials[1] = (self(plus, unit_nuisance, length, angle)
                       -self(minus, unit_nuisance, length, angle))/(plus[1]-minus[1])
        unit = self(shape, unit_nuisance, length, angle)
        columns = [nuisance[3]*v for v in partials[:shared]]
        columns += [np.ones_like(self.xx), self.xx, self.yy, unit,
                    nuisance[3]*partials[count+2], nuisance[3]*partials[count+3]]
        return np.stack([v.ravel() for v in columns], axis=1)

    def nuisance_jacobian(self, shape: np.ndarray, nuisance: np.ndarray,
                          length: float, angle: float) -> np.ndarray:
        """Heldout derivatives leave the learned shape and motion fixed."""
        partials = unit_derivatives(shape, nuisance[4:6], length, angle,
                                    self.nominal_angle, (self.sx, self.sy), self._cdf, nuisance_only=True)
        unit = self(shape, np.r_[0., 0., 0., 1., nuisance[4:6]], length, angle)
        columns = [np.ones_like(self.xx), self.xx, self.yy, unit,
                    nuisance[3]*partials[-2], nuisance[3]*partials[-1]]
        return np.stack([v.ravel() for v in columns], axis=1)
