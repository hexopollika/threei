"""Window-lifetime settings and diagnostic results for one source frame."""
from dataclasses import dataclass, field

from napari.layers import Image

from threei.ui.psf.parameters_widgets import parameters_t
from threei.ui.psf.task import request_t, result_t
from threei.processing.psf_models import diagnostic_model_t, window_policy_t
from threei.processing.reconstruction.models import options_t


@dataclass(frozen=True, slots=True)
class identity_t:
    data_id: int
    path: str
    hdu: int


def identity(layer) -> identity_t:
    return identity_t(id(layer.data), str(layer.metadata.get('fits_path', '')),
                      int(layer.metadata.get('fits_hdu_index') if layer.metadata.get('fits_hdu_index') is not None else -1))


@dataclass(frozen=True, slots=True)
class settings_t:
    parameters: parameters_t = parameters_t()
    candidates: str = 'gaia'
    exclusion: str = 'auto'
    radius: int = 256
    diagnostic_model: diagnostic_model_t = 'moffat'
    window_policy: window_policy_t = 'fixed65'
    reconstruction: options_t = options_t()
    use_image_masks: bool = True


@dataclass(slots=True)
class state_t:
    identity: identity_t
    settings: settings_t = field(default_factory=settings_t)
    request: request_t | None = None
    result: result_t | None = None
    stamp: tuple[int, int] | None = None
    status: str = ''


@dataclass(frozen=True, slots=True)
class source_snapshot_t:
    layer: Image
    data: object
    identity: identity_t
    stamp: tuple[int, int] | None
