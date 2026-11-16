# Copyright (c) 2026 Sattarov T.N.
# Licensed under the MIT License
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable
import warnings

from threei.ui.masks.registry import image_mask_registry_t

from threei.ui.center_locator_controller import center_locator_controller_t
from threei.ui.layer_bundle.contracts import state_contributor_t
from threei.ui.filters.ls.highlight import mags_highlight_manager_t
from threei.ui.observation.controller import observation_controller_t


@dataclass(slots=True, frozen=True)
class contributor_t:
    name: str
    snapshot_for_layer: Callable[[object], dict | None]
    restore_for_layer: Callable[[object, dict], None]


def contributor_from_component(
    name: str,
    component,
) -> contributor_t | None:
    if not isinstance(component, state_contributor_t):
        return None
    return contributor_t(
        str(name),
        component.layer_bundle_snapshot_for_layer,
        component.restore_layer_bundle_snapshot,
    )


def contributors_for_viewer(viewer) -> tuple[contributor_t, ...]:
    contributors = []
    center_locator = center_locator_controller_t.get(viewer)
    center_contributor = contributor_from_component("core_search", center_locator)
    if center_contributor is not None:
        contributors.append(center_contributor)
    observation = observation_controller_t.get(viewer)
    observation_contributor = contributor_from_component("observation", observation)
    if observation_contributor is not None:
        contributors.append(observation_contributor)
    try:
        highlights = mags_highlight_manager_t.get(viewer)
    except TypeError:
        highlights = None
    highlight_contributor = contributor_from_component("mags_highlight", highlights)
    if highlight_contributor is not None:
        contributors.append(highlight_contributor)
    try:
        masks = image_mask_registry_t.get(viewer)
    except TypeError:
        masks = None
    mask_contributor = contributor_from_component("image_masks", masks)
    if mask_contributor is not None:
        contributors.append(mask_contributor)
    return tuple(contributors)


def snapshot_controllers(viewer, layer) -> dict[str, dict]:
    snapshots = {}
    for contributor in contributors_for_viewer(viewer):
        snapshot = contributor.snapshot_for_layer(layer)
        if isinstance(snapshot, dict) and snapshot:
            snapshots[contributor.name] = snapshot
    return snapshots


def restore_controllers(
    viewer,
    layer,
    snapshots: dict[str, dict],
    *,
    checkpoint: Callable[[str], None] | None = None,
) -> None:
    by_name = {
        contributor.name: contributor for contributor in contributors_for_viewer(viewer)
    }
    for name, snapshot in dict(snapshots or {}).items():
        if checkpoint is not None:
            checkpoint("Restoring layer settings…")
        contributor = by_name.get(str(name))
        if not isinstance(snapshot, dict):
            raise ValueError(f"Invalid controller snapshot: {name}")
        if contributor is None:
            warnings.warn(
                f"Layer bundle controller is unavailable: {name}; its state was not restored",
                stacklevel=2,
            )
            continue
        contributor.restore_for_layer(layer, snapshot)


__all__ = [
    "contributor_from_component",
    "contributor_t",
    "contributors_for_viewer",
    "restore_controllers",
    "snapshot_controllers",
]
