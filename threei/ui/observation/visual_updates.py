"""Stable node matching and property comparisons for reusable Vispy visuals."""
from typing import Any
from dataclasses import dataclass
import numpy as np


def _keys(components: dict[str, list[int]]) -> dict[int, tuple[tuple[str, ...], int]]:
    memberships: dict[int, list[str]] = {}
    for name, indices in components.items():
        for index in indices:
            memberships.setdefault(index, []).append(name)
    counts: dict[tuple[str, ...], int] = {}
    result = {}
    for index, names in sorted(memberships.items()):
        group = tuple(sorted(names))
        ordinal = counts.get(group, 0)
        result[index] = (group, ordinal)
        counts[group] = ordinal + 1
    return result


def reusable_nodes(old_components: dict[str, list[int]], new_components: dict[str, list[int]],
                   old_nodes: dict[int, Any], pool: list[Any]) -> tuple[dict[int, Any], list[Any]]:
    old = {key: old_nodes[index] for index, key in _keys(old_components).items() if index in old_nodes}
    selected = {index: old[key] for index, key in _keys(new_components).items() if key in old}
    used = {id(node) for node in selected.values()}
    return selected, [node for node in pool if id(node) not in used]


def same_position(current, position) -> bool:
    if current is None:
        return False
    a, b = np.asarray(current), np.asarray(position)
    if a.ndim == 1:
        a = a[None, :]
    if b.ndim == 1:
        b = b[None, :]
    return bool(np.array_equal(a[:, :2], b[:, :2]))


def same_color(current, color) -> bool:
    if current is None:
        return False
    from vispy.color import ColorArray
    return bool(np.array_equal(ColorArray(current).rgba, ColorArray(color).rgba))


def color_key(value) -> str | tuple:
    return value if isinstance(value, str) else tuple(np.asarray(value).ravel())


@dataclass(frozen=True, slots=True)
class line_state_t:
    points: tuple[tuple[float, float], ...]
    color: str | tuple
    width: float
    filled: bool = False


@dataclass(frozen=True, slots=True)
class text_state_t:
    text: str
    color: str | tuple
    font_family: str
    font_size: float
    pos: tuple[float, float]
    anchor_y: str
