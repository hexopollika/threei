"""Analytic image derivatives at fixed Moffat beta, including trail and centering."""
import numpy as np
from scipy.special import gammaln

from threei.processing.reconstruction.trail_cdf import cdf_t


def unit_derivatives(shape: np.ndarray, center: np.ndarray, length: float, angle: float,
                     nominal_angle: float, samples: tuple[np.ndarray, np.ndarray], cdf: cdf_t,
                     *, nuisance_only: bool = False) -> np.ndarray:
    """Columns: shape, length, angle, center X/Y. Beta is supplied by the caller."""
    width, beta, ratio, rho = shape[:4]
    count = len(shape)
    sx, sy = samples
    c, s = np.cos(nominal_angle-angle), np.sin(nominal_angle-angle)
    rotation = np.array([[c, -s], [s, c]])
    matrix = rotation@np.array([[ratio*ratio, rho*ratio], [rho*ratio, 1.]])@rotation.T
    gamma = width*np.sqrt(2*beta)*np.sqrt(matrix[1, 1])
    rotated_ratio = np.sqrt(matrix[0, 0]/matrix[1, 1])
    rotated_rho = matrix[0, 1]/np.sqrt(matrix[0, 0]*matrix[1, 1])
    conditional = gamma*rotated_ratio*np.sqrt(1-rotated_rho*rotated_rho)
    slope = rotated_rho*rotated_ratio
    normalizer = (beta-1)/(np.pi*gamma*conditional)
    cosine, sine = np.cos(angle), np.sin(angle)
    weight = shape[6] if count == 7 else .5
    offset = shape[4:6] if count >= 6 else np.zeros(2)
    derivatives = np.zeros((count+4, *sx.shape[1:]))
    components = ((1., 0., 0.),) if count == 4 else (
        (weight, 2*(1-weight), 1.), (1-weight, -2*weight, -1.))
    for fraction, coefficient, fraction_sign in components:
        x, y = sx-center[0]-coefficient*offset[0], sy-center[1]-coefficient*offset[1]
        along, across = x*cosine+y*sine, -x*sine+y*cosine
        a = 1+(across/gamma)**2
        shifted = along-slope*across
        if length == 0:
            q = a+(shifted/conditional)**2
            core = normalizer*q**(-beta)
        else:
            scale = conditional*np.sqrt(a)
            integral = np.exp(.5*np.log(np.pi)+gammaln(beta-.5)-gammaln(beta))*scale*a**(-beta)
            factor = np.sqrt(2*beta-1)/scale
            plus, minus = factor*(shifted+length/2), factor*(shifted-length/2)
            difference = cdf(2*beta-1, plus, minus)
            prefactor = normalizer*integral/length
            core = prefactor*difference
            pdf_normalizer = np.exp(gammaln(beta)-gammaln(beta-.5))/np.sqrt((2*beta-1)*np.pi)
            pdf_plus = pdf_normalizer*(1+plus*plus/(2*beta-1))**(-beta)
            pdf_minus = pdf_normalizer*(1+minus*minus/(2*beta-1))**(-beta)
        for j in range(count+2 if nuisance_only else 0, count+4):
            if j == 1:
                continue
            dwidth, dratio, drho = float(j == 0), float(j == 2), float(j == 3)
            dlength, dangle = float(j == count), float(j == count+1)
            dweight = float(count == 7 and j == 6)
            dmatrix_y = ((2*s*s*ratio+2*s*c*rho)*dratio+2*s*c*ratio*drho
                         -(2*s*c*(ratio*ratio-1)+2*(c*c-s*s)*rho*ratio)*dangle)
            dmatrix_xy = ((2*c*s*ratio+(c*c-s*s)*rho)*dratio+(c*c-s*s)*ratio*drho
                          -((c*c-s*s)*(ratio*ratio-1)-4*s*c*rho*ratio)*dangle)
            dgamma = dwidth/width+.5*dmatrix_y/matrix[1, 1]
            dconditional = dwidth/width+dratio/ratio-rho*drho/(1-rho*rho)-.5*dmatrix_y/matrix[1, 1]
            dslope = dmatrix_xy/matrix[1, 1]-slope*dmatrix_y/matrix[1, 1]
            dx = -float(j == count+2)-coefficient*float(count >= 6 and j == 4)+2*offset[0]*dweight
            dy = -float(j == count+3)-coefficient*float(count >= 6 and j == 5)+2*offset[1]*dweight
            dalong = dx*cosine+dy*sine+across*dangle
            dacross = -dx*sine+dy*cosine-along*dangle
            da = 2*across/gamma**2*dacross-2*(across/gamma)**2*dgamma
            dshifted = dalong-slope*dacross-across*dslope
            if length == 0:
                dq = da+2*shifted/conditional**2*dshifted-2*(shifted/conditional)**2*dconditional
                derivative = core*(-dgamma-dconditional-beta*dq/q)
            else:
                dscale = dconditional+.5*da/a
                dplus = factor*(dshifted+dlength/2)-plus*dscale
                dminus = factor*(dshifted-dlength/2)-minus*dscale
                ddifference = pdf_plus*dplus-pdf_minus*dminus
                derivative = prefactor*(ddifference+difference*(-dgamma+(.5-beta)*da/a-dlength/length))
            derivatives[j] += (fraction*derivative+fraction_sign*dweight*core).mean(axis=0)
    return derivatives
