"""Bounded local-peak proposals; source identity is never inferred from a peak."""
from dataclasses import dataclass

import numpy as np
from scipy.ndimage import maximum_filter, convolve

from threei.operation import checkpoint
from threei.processing.frame_data import prepared_frame_t


@dataclass(frozen=True, slots=True)
class detection_policy_t:
    tile_size: int = 128
    threshold_snr: float = 10.0
    maximum_candidates: int = 64


@dataclass(frozen=True, slots=True)
class detection_result_t:
    candidates_xy: tuple[tuple[float, float], ...]
    detected_count: int
    notes: tuple[str, ...]


def detect_candidates(frame: prepared_frame_t,
                      policy: detection_policy_t = detection_policy_t()) -> detection_result_t:
    """Rank local maxima by local background significance, then cap fit work.

    Tile median/MAD is only a detection heuristic, not photometric calibration.
    Crowding, coma wings and spatial noise may invalidate it. The caller must
    exclude the target and send proposals through profile quality checks.
    """
    checkpoint('Finding PSF candidates')
    if (not isinstance(policy.tile_size, int) or policy.tile_size < 16
            or not isinstance(policy.maximum_candidates, int) or policy.maximum_candidates < 1
            or not np.isfinite(policy.threshold_snr) or policy.threshold_snr <= 0):
        raise ValueError('Invalid PSF detection policy')
    data = np.asarray(frame.science)
    if (data.ndim != 2 or np.iscomplexobj(data) or frame.valid_mask.shape != data.shape
            or frame.valid_mask.dtype != np.bool_
            or (frame.variance is not None and frame.variance.shape != data.shape)):
        raise ValueError('Detection requires real 2D science and matching mask/variance')
    valid = frame.valid_mask & np.isfinite(data)
    height, width = data.shape
    candidates: list[tuple[float, int, int]] = []
    detected_count = 0
    size = policy.tile_size
    for y in range(0, height, size):
        for x in range(0, width, size):
            checkpoint('Finding PSF candidates', y, height, 'rows')
            region = np.s_[y:min(y+size, height), x:min(x+size, width)]
            good = valid[region]
            values = data[region][good]
            if values.size < 32:
                continue
            background = float(np.median(values))
            noise = float(1.4826 * np.median(np.abs(values - background)))
            if frame.variance is None:
                if noise <= 0 or not np.isfinite(noise):
                    continue
                significance = (data[region] - background) / noise
            else:
                variance = frame.variance[region]
                usable = np.isfinite(variance) & (variance > 0)
                good = good & usable
                significance = (data[region] - background) / np.sqrt(np.where(usable, variance, np.inf))
            # Halo avoids duplicate maxima at tile boundaries.
            top, left = max(0, y-3), max(0, x-3)
            bottom, right = min(height, y+size+3), min(width, x+size+3)
            halo = np.where(valid[top:bottom, left:right], data[top:bottom, left:right], -np.inf)
            maxima = maximum_filter(halo, size=5, mode='constant', cval=-np.inf)
            peak_map = np.isfinite(halo) & (halo == maxima)
            # Plateaus and isolated hot pixels must not exhaust the fit budget.
            isolated = convolve(peak_map.astype(np.int8), np.ones((3, 3), dtype=np.int8),
                                mode='constant', cval=0) == 1
            support_noise = noise
            if frame.variance is not None:
                usable_variance = frame.variance[region][good]
                support_noise = float(np.sqrt(np.median(usable_variance))) if usable_variance.size else np.inf
            support = np.isfinite(halo) & (halo > background + 3 * support_noise)
            broad = convolve(support.astype(np.int8), np.ones((3, 3), dtype=np.int8),
                             mode='constant', cval=0) >= 5
            local = np.s_[y-top:y-top+good.shape[0], x-left:x-left+good.shape[1]]
            peaks = good & peak_map[local] & isolated[local] & broad[local] & (significance >= policy.threshold_snr)
            rows, columns = np.nonzero(peaks)
            detected_count += len(rows)
            scores = significance[rows, columns]
            order = np.lexsort((columns, rows, -scores))[:policy.maximum_candidates]
            candidates.extend((float(scores[i]), int(rows[i])+y, int(columns[i])+x) for i in order)
            candidates.sort(key=lambda item: (-item[0], item[1], item[2]))
            del candidates[policy.maximum_candidates:]
    notes = ['Local peaks are candidates, not confirmed stars; inspect profile diagnostics.']
    if detected_count > len(candidates):
        notes.append(f'Candidate limit: fitting {len(candidates)} of {detected_count} detected peaks.')
    if not candidates:
        notes.append('No significant peaks with usable local noise.')
    checkpoint('Candidates ready', len(candidates), len(candidates), 'candidates')
    return detection_result_t(tuple((float(x), float(y)) for _, y, x in candidates),
                              detected_count, tuple(notes))
