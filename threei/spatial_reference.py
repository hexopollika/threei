# Copyright (c) 2026 Sattarov T.N.
# Licensed under the MIT License
from __future__ import annotations

from typing import Any

from astropy.io import fits
from astropy.wcs import WCS


SPATIAL_REFERENCE_METADATA_KEY = "spatial_reference"
SPATIAL_REFERENCE_TYPE_KEY = "__threei_type__"
SPATIAL_REFERENCE_TYPE_WCS = "threei.spatial_reference.wcs.v1"
SPATIAL_REFERENCE_KIND_FITS_WCS = "fits_wcs"
SPATIAL_REFERENCE_HEADER_CARDS_KEY = "header_cards"
SPATIAL_REFERENCE_SCHEMA_VERSION = 1
WCS_SOURCE_METADATA_KEYS = (
    "pipeline_wcs",
    "sr_hr_wcs",
)


def spatial_reference_payload_from_metadata(
    metadata: dict[str, Any],
    *,
    wcs_source_metadata_keys: tuple[str, ...] = WCS_SOURCE_METADATA_KEYS,
) -> dict[str, Any] | None:
    if not isinstance(metadata, dict):
        return None
    spatial_reference = metadata.get(SPATIAL_REFERENCE_METADATA_KEY)
    if spatial_reference_wcs(spatial_reference) is not None:
        return dict(spatial_reference)
    for key in wcs_source_metadata_keys:
        payload = spatial_reference_payload_from_wcs(
            metadata.get(key),
            source_metadata_key=key,
        )
        if payload is not None:
            return payload
    return None


def spatial_reference_payload_from_wcs(
    value: Any,
    *,
    source_metadata_key: str = "",
) -> dict[str, Any] | None:
    wcs = normalized_celestial_wcs(value)
    if wcs is None:
        return None
    try:
        header = wcs.to_header(relax=True)
    except Exception:
        return None
    cards = []
    for card in header.cards:
        try:
            card_image = str(card.image)
        except Exception:
            continue
        if card_image:
            cards.append(card_image)
    if not cards:
        return None
    payload: dict[str, Any] = {
        SPATIAL_REFERENCE_TYPE_KEY: SPATIAL_REFERENCE_TYPE_WCS,
        "kind": SPATIAL_REFERENCE_KIND_FITS_WCS,
        "schema_version": SPATIAL_REFERENCE_SCHEMA_VERSION,
        SPATIAL_REFERENCE_HEADER_CARDS_KEY: cards,
    }
    source_key = str(source_metadata_key or "")
    if source_key:
        payload["source_metadata_key"] = source_key
    return payload


def spatial_reference_wcs(value: Any) -> WCS | None:
    wcs = normalized_celestial_wcs(value)
    if wcs is not None:
        return wcs
    if not isinstance(value, dict):
        return None
    if str(value.get(SPATIAL_REFERENCE_TYPE_KEY, "")) != SPATIAL_REFERENCE_TYPE_WCS:
        return None
    if str(value.get("kind", "")) != SPATIAL_REFERENCE_KIND_FITS_WCS:
        return None
    cards = value.get(SPATIAL_REFERENCE_HEADER_CARDS_KEY)
    if not isinstance(cards, (tuple, list)):
        return None
    header = fits.Header()
    for card_text in cards:
        try:
            card = fits.Card.fromstring(str(card_text))
            header.append(card, end=True)
        except Exception:
            continue
    if not header:
        return None
    try:
        return normalized_celestial_wcs(WCS(header))
    except Exception:
        return None


def normalized_celestial_wcs(value: Any) -> WCS | None:
    if not isinstance(value, WCS):
        return None
    try:
        wcs = value.celestial
    except Exception:
        wcs = value
    try:
        if not bool(wcs.has_celestial):
            return None
    except Exception:
        return None
    return wcs


__all__ = [
    "SPATIAL_REFERENCE_HEADER_CARDS_KEY",
    "SPATIAL_REFERENCE_KIND_FITS_WCS",
    "SPATIAL_REFERENCE_METADATA_KEY",
    "SPATIAL_REFERENCE_SCHEMA_VERSION",
    "SPATIAL_REFERENCE_TYPE_KEY",
    "SPATIAL_REFERENCE_TYPE_WCS",
    "WCS_SOURCE_METADATA_KEYS",
    "normalized_celestial_wcs",
    "spatial_reference_payload_from_metadata",
    "spatial_reference_payload_from_wcs",
    "spatial_reference_wcs",
]
