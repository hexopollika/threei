"""Own immutable mask recipe bindings; current source edits invalidate replay."""
from weakref import WeakKeyDictionary
from threei.image_exclusion import from_payload
from threei.ui.masks.scientific import capture


class controller_t:
    def __init__(self, getter=None):
        self.getter = getter
        self._recipe = WeakKeyDictionary()

    def capture(self, layer) -> dict:
        current = capture(layer, self.getter)
        saved = self._recipe.get(layer)
        if saved is not None and saved != current:
            raise ValueError('Saved MFSR image masks changed; select source layers and start a new reconstruction')
        return current.to_payload()

    def restore_recipe(self, layers, payloads):
        self.clear_recipe()
        if payloads is None:
            return
        if not isinstance(payloads, list) or len(payloads) != len(layers):
            raise ValueError('Image mask recipe requires one snapshot per input')
        for layer, payload in zip(layers, payloads, strict=True):
            value = from_payload(payload)
            if value.shape != tuple(layer.data.shape):
                raise ValueError('Saved image mask source shape changed')
            self._recipe[layer] = value

    def snapshot_recipe(self, layers):
        if not self._recipe or any(layer not in self._recipe for layer in layers):
            return None
        return [self._recipe[layer].to_payload() for layer in layers]

    def clear_recipe(self):
        self._recipe.clear()

    def cleanup(self):
        self.clear_recipe()
        self.getter = None
