from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Any, Mapping


@dataclass(slots=True, frozen=True)
class palette_t:
    measurement_area: str = "#00ffff"
    measurement_labels: str = "#ffff00"
    compass_axes: str = "#00ffff"
    sun_direction: str = "#ffff00"
    info: str = "#ffff00"
    author: str = "#ffff00"
    geometry_coma: str = "#00e5ff"
    geometry_orbit: str = "#ff40c8"
    geometry_sun: str = "#ffff00"
    geometry_text: str = "#bdd8e8"


DEFAULT = palette_t()


def normalize_color(value: Any, fallback: str) -> str:
    named = {
        "black": "#000000",
        "white": "#ffffff",
        "red": "#ff0000",
        "green": "#008000",
        "blue": "#0000ff",
        "yellow": "#ffff00",
        "cyan": "#00ffff",
        "magenta": "#ff00ff",
        "orange": "#ffa500",
    }
    text = str(value or "").strip().lower()
    text = named.get(text, text)
    if re.fullmatch(r"#[0-9a-f]{3}", text):
        text = "#" + "".join(character * 2 for character in text[1:])
    if re.fullmatch(r"#[0-9a-f]{6}", text):
        return text
    fallback_text = named.get(str(fallback or "").strip().lower(), str(fallback or "").strip().lower())
    return fallback_text if re.fullmatch(r"#[0-9a-f]{6}", fallback_text) else "#ffffff"


def normalize(value: palette_t | None) -> palette_t:
    source = value if isinstance(value, palette_t) else DEFAULT
    return palette_t(
        measurement_area=normalize_color(source.measurement_area, DEFAULT.measurement_area),
        measurement_labels=normalize_color(source.measurement_labels, DEFAULT.measurement_labels),
        compass_axes=normalize_color(source.compass_axes, DEFAULT.compass_axes),
        sun_direction=normalize_color(source.sun_direction, DEFAULT.sun_direction),
        info=normalize_color(source.info, DEFAULT.info),
        geometry_coma=normalize_color(source.geometry_coma, DEFAULT.geometry_coma),
        geometry_orbit=normalize_color(source.geometry_orbit, DEFAULT.geometry_orbit),
        geometry_sun=normalize_color(source.geometry_sun, DEFAULT.geometry_sun),
        geometry_text=normalize_color(source.geometry_text, DEFAULT.geometry_text),
        author=normalize_color(source.author, DEFAULT.author),
    )

def from_mapping(value: Any) -> palette_t:
    payload: Mapping[str, Any] = value if isinstance(value, Mapping) else {}
    return normalize(
        palette_t(
            measurement_area=payload.get("measurement_area", DEFAULT.measurement_area),
            measurement_labels=payload.get("measurement_labels", DEFAULT.measurement_labels),
            compass_axes=payload.get("compass_axes", DEFAULT.compass_axes),
            sun_direction=payload.get("sun_direction", DEFAULT.sun_direction),
            info=payload.get("info", DEFAULT.info),
            geometry_coma=payload.get("geometry_coma", DEFAULT.geometry_coma),
            geometry_orbit=payload.get("geometry_orbit", DEFAULT.geometry_orbit),
            geometry_sun=payload.get("geometry_sun", DEFAULT.geometry_sun),
            geometry_text=payload.get("geometry_text", DEFAULT.geometry_text),
            author=payload.get("author", DEFAULT.author),
        )
    )
