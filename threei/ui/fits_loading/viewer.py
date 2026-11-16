"""Public Viewer.open boundary shared by napari menus, reader choice and drops."""
from os import fspath
from pathlib import Path

from napari import Viewer

from .host import fits_host_t


class workspace_viewer_t(Viewer):
    def open(self, path, *, stack=False, plugin="napari", layer_type=None, **kwargs):
        paths = list(path) if isinstance(path, (list, tuple)) else [path]
        is_fits = bool(paths) and all(
            isinstance(item, (str, Path)) and Path(fspath(item)).suffix.lower() in {".fits", ".fit", ".fts"}
            for item in paths
        )
        host = fits_host_t.get(self)
        if (host is not None and is_fits and stack is False
                and plugin in (None, "napari", "napari-fits-hdu")
                and layer_type in (None, "image")):
            return host.open([str(item) for item in paths], kwargs)
        return super().open(path, stack=stack, plugin=plugin, layer_type=layer_type, **kwargs)
