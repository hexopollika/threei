"""Read-only PSF capabilities required by the MFSR panel."""
from typing import Protocol

from napari.layers import Image

from threei.processing.frame_data import sampled_psf_t
from threei.ui.psf.readiness import readiness_t


class provider_t (Protocol):
    def readiness (self, layer: Image) -> readiness_t:
        """Inspect diagnostic availability for a source layer."""
        ...

    def kernel_snapshot (self, layer: Image) -> sampled_psf_t:
        """Return an independent current kernel or raise ValueError if unavailable."""
        ...
