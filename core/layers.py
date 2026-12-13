"""Layer types for the non-destructive document.

A Layer produces an `effect` image from an incoming base, then the document
composites that effect back through the layer's mask + blend mode. Keeping the
"produce effect" and "composite" steps separate is what makes every op maskable
by the same code path (a global adjustment is just a layer with no mask).
"""
from __future__ import annotations

import threading
from collections import OrderedDict
from dataclasses import dataclass, field

import numpy as np

from . import blend, ops
from .mask import Mask


# Shared cache for expensive effects (AI erase, paste blending, warps), keyed by
# everything the result depends on: the incoming image, the layer kind, its
# params and its mask. Shared — not per layer — so undo / redo / History, which
# restore *copies* of layers, reuse fills that were already computed instead of
# running the AI again. Bounded by total size; least-recently-used goes first.
_EFFECT_CACHE: "OrderedDict[tuple, np.ndarray]" = OrderedDict()
EFFECT_CACHE_BYTES = 600 * 1024 * 1024
_CACHE_LOCK = threading.Lock()                 # renders run on worker threads


def _cache_get(key):
    with _CACHE_LOCK:
        img = _EFFECT_CACHE.get(key)
        if img is not None:
            _EFFECT_CACHE.move_to_end(key)
        return img


def _cache_put(key, img: np.ndarray) -> None:
    with _CACHE_LOCK:
        _EFFECT_CACHE[key] = img
        _EFFECT_CACHE.move_to_end(key)
        total = sum(v.nbytes for v in _EFFECT_CACHE.values())
        while total > EFFECT_CACHE_BYTES and len(_EFFECT_CACHE) > 1:
            _, old = _EFFECT_CACHE.popitem(last=False)
            total -= old.nbytes


def clear_effect_cache() -> None:
    with _CACHE_LOCK:
        _EFFECT_CACHE.clear()


def _base_signature(base: np.ndarray) -> tuple:
    """Fingerprint of the WHOLE image (every pixel), so any edit underneath —
    however small — gives a different key and never reuses a stale fill."""
    return (base.shape, hash(np.ascontiguousarray(base).tobytes()))


@dataclass
class Layer:
    kind: str                          # "adjust" | "heal" | "pixel"
    name: str = ""                     # user-facing label
    params: dict = field(default_factory=dict)
    mask: Mask | None = None
    blend_mode: str = "normal"
    opacity: float = 1.0
    visible: bool = True
    # cache for expensive effects (heal/LaMa): {signature: effect_image}
    _cache: dict = field(default_factory=dict, repr=False, compare=False)

    # --- effect production -------------------------------------------------

    def _effect(self, base: np.ndarray) -> np.ndarray:
        if self.kind == "adjust":
            return ops.apply_op(base, self.params.get("op", ""), self.params.get("args", {}))
        if self.kind == "adjust_set":
            out = base
            for name, args in self.params.get("recipe", []):
                out = ops.apply_op(out, name, args)
            return out
        if self.kind in ("heal", "paste", "warp"):
            sig = (_base_signature(base), self.kind, repr(self.params), repr(self.mask))
            hit = _cache_get(sig)
            if hit is None:
                hit = self._expensive_effect(base)
                _cache_put(sig, hit)
            return hit
        if self.kind == "pixel":
            # params["rgba"] pre-placed at full canvas size (BGR), params["alpha"] HxW
            return self.params.get("rgba", base)
        return base

    def _expensive_effect(self, base: np.ndarray) -> np.ndarray:
        if self.kind == "heal":
            from . import heal   # lazy: heal may pull optional backends
            return heal.apply(base, self.params, self._resolve_mask(base))
        if self.kind == "paste":
            from . import blend
            p = self.params
            return blend.place_and_blend(base, p["src"], p["alpha"], p["cx"], p["cy"],
                                         p["scale"], p.get("mixed", False),
                                         p.get("match", True))
        if self.kind == "warp":
            from . import warp
            return warp.apply(base, self.params["fx"], self.params["fy"])
        return base

    def __deepcopy__(self, memo):
        # copy everything EXCEPT the (large, disposable) render cache — keeps the
        # undo history from holding megabytes of cached heal results.
        import copy as _copy
        clone = Layer(
            kind=self.kind, name=self.name,
            params=_copy.deepcopy(self.params, memo),
            mask=_copy.deepcopy(self.mask, memo),
            blend_mode=self.blend_mode, opacity=self.opacity, visible=self.visible,
        )
        return clone

    def _resolve_mask(self, base: np.ndarray) -> np.ndarray | None:
        if self.mask is None or self.mask.is_empty():
            return None
        h, w = base.shape[:2]
        return self.mask.resolve(h, w, guide=base)

    # --- compositing -------------------------------------------------------

    def render_onto(self, base: np.ndarray) -> np.ndarray:
        """Apply this layer to `base`, return the new base."""
        if not self.visible or self.opacity <= 0:
            return base
        effect = self._effect(base)

        # heal already returns a fully-composited image (fills the hole);
        # blend it through the mask so opacity/feather still apply.
        mask = self._resolve_mask(base)
        return blend.composite(base, effect, mask, self.blend_mode, self.opacity)
