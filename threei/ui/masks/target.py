"""Transient target exclusion using the same ellipse contract as image masks."""
from dataclasses import dataclass
from typing import cast

import numpy as np
from scipy import ndimage as ndi

from threei.analysis.mask_geometry import component_geometry, robust_sigma
from threei.operation import checkpoint
from threei.ui.masks.model import image_mask_t


class target_detection_error_t(ValueError):
    """An uncertain boundary must not silently become a fixed-radius mask."""


@dataclass(frozen=True, slots=True)
class exclusion_t:
    mask: image_mask_t
    shape: tuple[int, int]


@dataclass(frozen=True, slots=True)
class exclusion_overview_t:
    pixels: np.ndarray
    excluded: np.ndarray
    summary: str


def rasterize(mask: image_mask_t, shape: tuple[int, int]) -> np.ndarray:
    normalized = mask.normalized()
    if normalized is None:
        raise ValueError('Invalid target exclusion ellipse')
    yy, xx = np.ogrid[:shape[0], :shape[1]]
    dx = xx - normalized.center_yx[1]
    dy = yy - normalized.center_yx[0]
    angle = np.radians(normalized.angle_deg)
    major = dx*np.cos(angle) + dy*np.sin(angle)
    minor = -dx*np.sin(angle) + dy*np.cos(angle)
    return (major/normalized.radius_yx[1])**2 + (minor/normalized.radius_yx[0])**2 <= 1


def manual_target_mask(center_yx: tuple[float, float], radius: float) -> image_mask_t:
    mask = image_mask_t('psf-target', 'PSF target', True, 'ellipse', center_yx, (radius, radius))
    normalized = mask.normalized()
    if normalized is None:
        raise ValueError('A finite center and positive manual radius are required')
    return normalized


def _uncertain(reason: str):
    raise target_detection_error_t('Auto target exclusion: ' + reason + '. Use Manual radius or check the target center.')


def _local_background(data: np.ndarray, valid: np.ndarray,
                      center_yx: tuple[float, float], radius: int) -> tuple[np.ndarray, float]:
    """Fit a clipped plane around the target, not across unrelated mosaic edges."""
    yy, xx = np.indices(data.shape)
    dx = np.asarray((xx-center_yx[1])/radius)
    dy = np.asarray((yy-center_yx[0])/radius)
    distance = np.hypot(dx, dy)
    ring = (distance >= .65) & (distance <= 1)
    samples = ring & valid
    expected = np.pi*radius**2*(1-.65**2)
    if np.count_nonzero(samples) < max(128, .5*expected):
        _uncertain('insufficient valid local background around the target')
    for sx, sy in ((1, 1), (1, -1), (-1, 1), (-1, -1)):
        if np.count_nonzero(samples & (sx*dx >= 0) & (sy*dy >= 0)) < 16:
            _uncertain('local background does not surround the target')
    design = np.column_stack((np.ones(np.count_nonzero(samples)), dx[samples], dy[samples]))
    values = data[samples]
    keep = np.ones(values.size, dtype=bool)
    for _ in range(5):
        checkpoint('Measuring local target background')
        coefficients, _, rank, _ = np.linalg.lstsq(design[keep], values[keep], rcond=None)
        if rank < 3:
            _uncertain('local background plane is unconstrained')
        residual = values-design@coefficients
        noise = robust_sigma(residual[keep], float(np.median(residual[keep])))
        # A perfectly flat frame has only floating-point fit residuals.
        if not np.isfinite(noise) or noise <= np.finfo(float).eps*max(1., np.max(np.abs(values)))*100:
            _uncertain('local background noise cannot be measured')
        selected = np.abs(residual) <= 3*noise
        if np.count_nonzero(selected) < .5*values.size:
            _uncertain('local background is contaminated or unstable')
        if np.array_equal(selected, keep):
            break
        keep = selected
    pairs = samples[:, 1:] & samples[:, :-1]
    differences = (data[:, 1:]-data[:, :-1])[pairs]
    pixel_noise = robust_sigma(differences, float(np.median(differences)))/np.sqrt(2) if differences.size >= 64 else 0.
    if pixel_noise <= 0 or noise > 2.5*pixel_noise:
        _uncertain('local background contains extended structure or an unresolved gradient')
    plane = coefficients[0]+coefficients[1]*dx+coefficients[2]*dy
    return data-plane, float(noise)


def auto_target_mask(data: np.ndarray, valid: np.ndarray,
                     center_yx: tuple[float, float]) -> image_mask_t:
    checkpoint('Measuring target background')
    if data.ndim != 2 or valid.shape != data.shape or valid.dtype != np.bool_ or np.iscomplexobj(data):
        raise ValueError('Target detection requires real 2D data and a matching quality mask')
    if len(center_yx) != 2 or not np.all(np.isfinite(center_yx)):
        raise ValueError('Target center must be a finite pair')
    height, width = data.shape
    if not (0 <= center_yx[0] < height and 0 <= center_yx[1] < width):
        raise ValueError('Target center is outside the frame')
    valid = valid & np.isfinite(data)
    y, x = (min(size-1, int(round(value))) for value, size in zip(center_yx, data.shape))
    if not valid[y, x]:
        _uncertain('target center is masked or nonfinite')
    source_shape = data.shape
    radius = min(768, max(32, min(height, width)//4))
    y0, x0 = max(0, y-radius), max(0, x-radius)
    data = data[y0:min(height, y+radius+1), x0:min(width, x+radius+1)]
    valid = valid[y0:min(height, y+radius+1), x0:min(width, x+radius+1)]
    local_center = (center_yx[0]-y0, center_yx[1]-x0)
    residual, noise = _local_background(data, valid, local_center, radius)
    y, x = y-y0, x-x0
    height, width = data.shape
    checkpoint('Finding target region')
    weight = ndi.gaussian_filter(valid.astype(float), 1.5)
    smooth = ndi.gaussian_filter(np.where(valid, residual, 0), 1.5) / np.maximum(weight, 1e-12)
    usable = valid & (weight > .99)
    labels, _ = cast(tuple[np.ndarray, int], ndi.label(usable & (smooth > 1.5*noise), np.ones((3, 3))))
    label = int(labels[y, x])
    if not label:
        _uncertain('no significant region contains the target center')
    component = labels == label
    area = int(np.count_nonzero(component))
    fraction = area / (source_shape[0]*source_shape[1])
    if area < 9:
        _uncertain(f'target region is too small: {area} px, minimum 9 px')
    if fraction > .2:
        _uncertain(f'target region is too large: {area} px ({fraction:.1%} of frame), maximum 20%')
    if (np.any(component[0]) or np.any(component[-1]) or np.any(component[:, 0])
            or np.any(component[:, -1]) or np.any(component & ndi.binary_dilation(~usable))):
        _uncertain(f'target region ({area} px) reaches the local search boundary or invalid pixels')
    high_labels, _ = cast(tuple[np.ndarray, int], ndi.label(usable & (smooth > 2.5*noise), np.ones((3, 3))))
    high_id = int(high_labels[y, x])
    high_area = int(np.count_nonzero(high_labels == high_id)) if high_id else 0
    if not high_area or area > 3.5*high_area:
        _uncertain(f'target boundary is unstable: {area} px at 1.5 sigma versus {high_area} px at 2.5 sigma')
    # Distinct bright cores in the same low-level component suggest a blend.
    threshold = max(5*noise, .2*float(np.max(smooth[component])))
    cores, count = cast(tuple[np.ndarray, int], ndi.label(component & (smooth > threshold), np.ones((3, 3))))
    core_areas = np.bincount(cores.ravel(), minlength=count+1)[1:]
    if np.count_nonzero(core_areas >= 9) != 1 or not cores[y, x]:
        _uncertain('multiple bright cores or an ambiguous target peak')
    checkpoint('Building target exclusion ellipse')
    yy, xx = np.nonzero(component)
    geometry = component_geometry(yy, xx)
    angle = np.radians(geometry.angle_deg)
    dx, dy = xx-geometry.center_yx[1], yy-geometry.center_yx[0]
    major = dx*np.cos(angle) + dy*np.sin(angle)
    minor = -dx*np.sin(angle) + dy*np.cos(angle)
    enclosing = max(1., float(np.sqrt(np.max(
        (major/geometry.radius_yx[1])**2 + (minor/geometry.radius_yx[0])**2))))
    ry, rx = (radius*enclosing*1.2 + 4 for radius in geometry.radius_yx)
    cy, cx = geometry.center_yx
    extent_x = np.hypot(rx*np.cos(angle), ry*np.sin(angle))
    extent_y = np.hypot(rx*np.sin(angle), ry*np.cos(angle))
    if (cx-extent_x < 0 or cx+extent_x >= width or cy-extent_y < 0 or cy+extent_y >= height
            or np.pi*rx*ry > .3*source_shape[0]*source_shape[1]):
        _uncertain('the exclusion margin reaches the local search boundary or leaves too little sky')
    return image_mask_t('psf-target', 'PSF target', True, 'ellipse', (cy+y0, cx+x0),
                        (ry, rx), origin='auto', angle_deg=geometry.angle_deg)


def make_overview(data: np.ndarray, excluded: np.ndarray, mask: image_mask_t) -> exclusion_overview_t:
    checkpoint('Preparing target exclusion overview')
    step = max(1, int(np.ceil(max(data.shape)/512)))
    pixels = np.array(data[::step, ::step], dtype=float, copy=True)
    # Any excluded pixel in a thumbnail cell marks it, avoiding lost thin borders.
    padded = np.pad(excluded, ((0, (-data.shape[0]) % step), (0, (-data.shape[1]) % step)))
    selected = np.asarray(padded.reshape(pixels.shape[0], step, pixels.shape[1], step).any(axis=(1, 3)), dtype=bool)
    pixels.setflags(write=False)
    selected.setflags(write=False)
    mode = 'Auto' if mask.origin == 'auto' else 'Manual radius'
    summary = (f'{mode}: exclusion semiaxes {mask.radius_yx[0]:.1f} / {mask.radius_yx[1]:.1f} px; '
               f'angle {mask.angle_deg:.1f}°. Cyan: excluded area.')
    if mask.origin == 'auto':
        summary += ' Auto boundary is an estimate.'
    return exclusion_overview_t(pixels, selected, summary)
