"""Section-local object centroids for astrometry, independent of PSF fitting.

Detection uses a temporary filtered image and empirical background noise. SCI,
VAR and DQ are never modified. Connected footprints group repeated trail peaks;
unresolved blends and unstable centroids are withheld rather than forced apart.
"""
from dataclasses import dataclass
from collections import Counter

import numpy as np
from scipy.ndimage import gaussian_filter, median_filter, label, find_objects, map_coordinates, minimum_filter, maximum

from threei.operation import checkpoint
from threei.processing.frame_data import prepared_frame_t
from threei.source_geometry import geometry_t


@dataclass(frozen=True, slots=True)
class object_t:
    center_xy: tuple[float, float]
    bounds_xy: tuple[int, int, int, int]
    section: int
    area: int
    significance: float


@dataclass(frozen=True, slots=True)
class result_t:
    objects: tuple[object_t, ...]
    detected_count: int
    notes: tuple[str, ...]


def _mesh(image: np.ndarray, valid: np.ndarray, size: int = 64) -> tuple[np.ndarray, np.ndarray]:
    height, width = image.shape
    shape = ((height+size-1)//size, (width+size-1)//size)
    background = np.full(shape, np.nan)
    noise = np.full(shape, np.nan)
    for iy in range(shape[0]):
        for ix in range(shape[1]):
            region = np.s_[iy*size:min((iy+1)*size,height), ix*size:min((ix+1)*size,width)]
            values = image[region][valid[region]]
            if len(values) < 32:
                continue
            median = np.median(values)
            background[iy,ix] = median
            noise[iy,ix] = 1.4826*np.median(abs(values-median))
    finite = np.isfinite(background)
    if not np.any(finite):
        return np.zeros_like(image), np.full_like(image, np.inf)
    background[~finite] = np.median(background[finite])
    usable = np.isfinite(noise) & (noise > 0)
    noise[~usable] = np.median(noise[usable]) if np.any(usable) else np.inf
    y, x = np.indices(image.shape, dtype=float)
    coordinates = np.array([(y+.5)/size-.5, (x+.5)/size-.5])
    return (map_coordinates(background, coordinates, order=1, mode='nearest'),
            map_coordinates(noise, coordinates, order=1, mode='nearest'))


def _center(signal: np.ndarray, mask: np.ndarray) -> np.ndarray:
    weights = np.where(mask, np.maximum(signal, 0), 0)
    y, x = np.indices(signal.shape)
    total = weights.sum()
    return np.array([(weights*x).sum()/total, (weights*y).sum()/total])


def extract(frame: prepared_frame_t, geometry: geometry_t, maximum_objects: int = 2000) -> result_t:
    if (frame.science.shape != geometry.shape_yx or frame.science.ndim != 2
            or frame.valid_mask.shape != frame.science.shape or frame.valid_mask.dtype != np.bool_
            or np.iscomplexobj(frame.science) or not isinstance(maximum_objects, int) or maximum_objects < 1):
        raise ValueError('Object detection requires matching real science, mask and section geometry')
    objects = []
    rejected: Counter[str] = Counter()
    detected = 0
    quota = max(1, maximum_objects//max(len(geometry.sections), 1))
    for section_index, section in enumerate(geometry.sections):
        checkpoint('Finding objects for Gaia', section_index, len(geometry.sections), 'sections')
        x0,x1,y0,y1 = section.bounds_xy
        data = np.asarray(frame.science[y0:y1,x0:x1], dtype=float)
        valid = frame.valid_mask[y0:y1,x0:x1] & np.isfinite(data)
        if valid.sum() < 32:
            continue
        background, _ = _mesh(data, valid)
        residual = np.where(valid, data-background, 0)
        # Impulsive pixels are removed only from detection, never from source SCI.
        smooth = gaussian_filter(median_filter(residual, size=3), 1.2)
        safe = minimum_filter(valid.astype(np.uint8), size=7, mode='constant', cval=0).astype(bool)
        level, noise = _mesh(smooth, safe)
        signal = smooth-level
        footprint = safe & (signal > 3*noise)
        labels, count = label(footprint, structure=np.ones((3,3)))
        regions = find_objects(labels)
        areas = np.bincount(labels.ravel(), minlength=count+1)
        scores = np.asarray(maximum(np.divide(signal, noise, out=np.zeros_like(signal), where=noise>0),
                                    labels, np.arange(count+1)))
        significant = (areas >= 12) & (scores >= 5)
        significant[0] = False
        section_objects = []
        for number, region in enumerate(regions, 1):
            if region is None:
                continue
            if number % 64 == 0:
                checkpoint('Measuring object centroids')
            ys,xs = region
            mask = labels[region] == number
            area = int(mask.sum())
            score = float(np.max(signal[region][mask]/noise[region][mask]))
            if area < 12 or score < 5:
                continue
            detected += 1
            if max(mask.shape) > 64:
                rejected['extended footprint'] += 1
                continue
            pad = 5
            if (xs.start < pad or ys.start < pad or xs.stop+pad > data.shape[1]
                    or ys.stop+pad > data.shape[0]):
                rejected['section edge'] += 1
                continue
            outer = np.s_[ys.start-pad:ys.stop+pad, xs.start-pad:xs.stop+pad]
            if not np.all(safe[outer]):
                rejected['masked neighbourhood'] += 1
                continue
            # A separate significant footprint nearby makes its centroid ambiguous.
            neighbours = labels[outer]
            if np.any(significant[neighbours] & (neighbours != number)):
                rejected['neighbouring footprint'] += 1
                continue
            values = signal[region]
            center = _center(values, mask)
            core = mask & (values > max(float(np.max(values[mask]))*.5, 3*float(np.median(noise[region]))))
            cores, _ = label(core, structure=np.ones((3,3)))
            sizes = np.bincount(cores.ravel())[1:]
            if np.count_nonzero(sizes >= 4) > 1:
                rejected['multiple cores'] += 1
                continue
            high_center = _center(values, core)
            if np.linalg.norm(center-high_center) > 1:
                rejected['unstable centroid'] += 1
                continue
            section_objects.append(object_t((float(x0+xs.start+center[0]), float(y0+ys.start+center[1])),
                (x0+xs.start,x0+xs.stop,y0+ys.start,y0+ys.stop), section_index, area, score))
        section_objects.sort(key=lambda obj: (-obj.significance, obj.center_xy))
        rejected['section budget'] += max(0,len(section_objects)-quota)
        objects.extend(section_objects[:quota])
    if len(objects) > maximum_objects:
        rejected['total budget'] += len(objects)-maximum_objects
        objects = sorted(objects, key=lambda obj: (-obj.significance, obj.center_xy))[:maximum_objects]
    notes = ('Astrometry uses segmented object centroids; PSF shape acceptance is independent.',
             'Detection uses empirical noise on a filtered copy; original SCI/VAR/DQ are retained.',
             f'Objects: {len(objects)} eligible / {detected} significant footprints; '+
             ', '.join(f'{key}: {value}' for key,value in sorted(rejected.items()) if value))
    return result_t(tuple(objects), detected, notes)
