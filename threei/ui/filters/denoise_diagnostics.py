"""GUI ownership of optional denoise diagnostic image layers."""
from __future__ import annotations

import numpy as np

from threei.ui.layers import image_layer_adapter_t
from threei.ui.layers.metadata_policy import derived_image_metadata_from_source
from threei.ui.layers.napari_layer_guard import napari_layer_insert_guard_t


class diagnostic_layer_manager_t:
    def __init__(self, viewer, owner_name_getter):
        self.viewer = viewer
        self._owner_name_getter = owner_name_getter
        self.layers: dict[str, object] = {}

    def sync(self, output_layer, diagnostics):
        owner = output_layer.name
        self._adopt(owner)
        desired = {role for role, _image in diagnostics}
        for role in tuple(self.layers):
            if role not in desired:
                self._remove(self.layers.pop(role))
        adapter = image_layer_adapter_t(output_layer)
        for role, image in diagnostics:
            metadata = derived_image_metadata_from_source(adapter)
            # Diagnostic images are independent layers, not aliases of the
            # processing forest node referenced by their primary output.
            metadata.pop("pipeline_node", None)
            metadata.update(
                pipeline_denoise_diagnostic_owner=owner,
                pipeline_denoise_diagnostic_role=role,
            )
            existing = self.layers.get(role)
            if existing is None or existing not in self.viewer.layers:
                kwargs = adapter.build_add_image_kwargs(name=f"{owner}-[denoise:{role}]")
                kwargs["metadata"] = metadata
                with napari_layer_insert_guard_t(self.viewer):
                    existing = self.viewer.add_image(np.array(image, copy=True), **kwargs)
                self.layers[role] = existing
            else:
                existing.data = np.array(image, copy=True)
                existing.name = f"{owner}-[denoise:{role}]"
            adapter.copy_transform_to(existing)
            existing.metadata = metadata
            if role == "removed" or role.startswith("scale "):
                limit = float(np.percentile(np.abs(image), 99.5))
                if np.isfinite(limit) and limit > 0:
                    existing.contrast_limits = (-limit, limit)
                    existing.colormap = "coolwarm"

    def _adopt(self, owner):
        for layer in tuple(getattr(self.viewer, "layers", ())):
            metadata = getattr(layer, "metadata", {})
            if metadata.get("pipeline_denoise_diagnostic_owner") == owner:
                role = metadata.get("pipeline_denoise_diagnostic_role")
                if isinstance(role, str) and role not in self.layers:
                    self.layers[role] = layer

    def _remove(self, layer):
        if layer in self.viewer.layers:
            self.viewer.layers.remove(layer)

    def cleanup(self):
        self._adopt(self._owner_name_getter())
        for layer in tuple(self.layers.values()):
            self._remove(layer)
        self.layers.clear()
