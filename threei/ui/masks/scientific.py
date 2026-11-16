"""Capture only enabled source geometry, independent of names and visibility."""
from threei.image_exclusion import ellipse_t, snapshot_t
from threei.ui.masks.model import image_mask_snapshot_t


def capture(layer, getter=None) -> snapshot_t:
    shape = tuple(layer.data.shape)
    masks = getter(layer) if getter is not None else image_mask_snapshot_t('', ())
    ellipses = []
    for mask in masks.enabled_masks():
        normalized = mask.normalized()
        if normalized is None:
            raise ValueError('Invalid enabled image mask')
        ellipses.append(ellipse_t(normalized.center_yx, normalized.radius_yx, normalized.angle_deg))
    # Stable ordering and duplicate geometry do not alter the consumed pixel set.
    ellipses = sorted(set(ellipses), key=lambda item: (item.center_yx, item.radius_yx, item.angle_deg))
    result = snapshot_t(shape, tuple(ellipses))
    result.validate()
    return result
