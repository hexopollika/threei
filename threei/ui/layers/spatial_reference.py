# Copyright (c) 2026 Sattarov T.N.
# Licensed under the MIT License
"""Stable UI facade for project-level spatial-reference contracts."""

from threei.spatial_reference import (
    SPATIAL_REFERENCE_HEADER_CARDS_KEY,
    SPATIAL_REFERENCE_KIND_FITS_WCS,
    SPATIAL_REFERENCE_METADATA_KEY,
    SPATIAL_REFERENCE_SCHEMA_VERSION,
    SPATIAL_REFERENCE_TYPE_KEY,
    SPATIAL_REFERENCE_TYPE_WCS,
    WCS_SOURCE_METADATA_KEYS,
    normalized_celestial_wcs,
    spatial_reference_payload_from_metadata,
    spatial_reference_payload_from_wcs,
    spatial_reference_wcs,
)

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
