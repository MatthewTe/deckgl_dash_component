"""Patch helpers for DeckMap layers: send only what changed.

``DeckMap.layers`` is a dict keyed by layer id, so every operation is a
small ``dash.Patch`` addressed by id; no index lookups, and unrelated layers
are never resent. Each helper returns a Patch and accepts ``patch=`` to chain
several operations into one response::

    from dash import Input, Output, callback
    from dash_deckgl_map import layer_ops

    @callback(Output("map", "layers"), Input("opacity", "value"))
    def set_opacity(value):
        return layer_ops.update("dem", opacity=value)

    @callback(Output("map", "layers"), Input("swap", "n_clicks"))
    def swap(_):
        p = layer_ops.remove("old")
        return layer_ops.add(CogLayer(id="new", url=...), patch=p)

Adding and removing never needs ``layerOrder``: unlisted layers are drawn on
top. Use ``reorder`` (with ``Output("map", "layerOrder")``) only to change
the draw order. For high-frequency controls (sliders), see the clientside
equivalents in ``window.dash_deckgl_map.ops`` (docs/CALLBACK_PATTERNS.md).
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any

from dash import Patch

from .builders import _check_id, camel

__all__ = ["add", "update", "remove", "reorder", "to_dict"]


def _patch(patch: Patch | None) -> Patch:
    return patch if patch is not None else Patch()


def to_dict(layers: Iterable[Mapping[str, Any]]) -> dict[str, dict[str, Any]]:
    """Build the initial ``layers`` dict from layer specs, keeping order."""
    out: dict[str, dict[str, Any]] = {}
    for layer in layers:
        layer_id = _check_id(layer.get("id"))
        if layer_id in out:
            raise ValueError(f"duplicate layer id {layer_id!r}")
        out[layer_id] = dict(layer)
    return out


def add(layer: Mapping[str, Any], *, patch: Patch | None = None) -> Patch:
    """Add a layer, or replace the layer with the same id.

    A new layer is drawn above the existing ones (unless ``layerOrder``
    lists it). Replacing a layer with the same source keeps its loaded data.
    """
    layer_id = _check_id(layer.get("id"))
    p = _patch(patch)
    p[layer_id] = dict(layer)
    return p


def update(
    layer_id: str,
    *,
    patch: Patch | None = None,
    unset: Iterable[str] = (),
    **props: Any,
) -> Patch:
    """Change fields of one layer; only those fields are sent.

    Keyword names may be snake_case (``line_color``) or camelCase. Pass
    ``unset=["fill_color"]`` to remove fields (back to the default).
    Changing source fields (``url``, ``urls``, ``items``, ``data``) reloads
    the layer's data; anything else is applied without reloading.
    """
    _check_id(layer_id)
    p = _patch(patch)
    for key, value in props.items():
        if key in ("id", "type"):
            raise ValueError(f"cannot update {key!r}; remove and re-add the layer instead")
        p[layer_id][camel(key)] = dict(value) if isinstance(value, Mapping) else value
    for key in unset:
        del p[layer_id][camel(key)]
    return p


def remove(layer_id: str, *, patch: Patch | None = None) -> Patch:
    """Remove a layer. ``layerOrder`` entries for it are ignored afterwards."""
    _check_id(layer_id)
    p = _patch(patch)
    del p[layer_id]
    return p


def reorder(ids: Iterable[str]) -> list[str]:
    """Validate and return a draw order (bottom first) for ``layerOrder``.

    Layers not listed are drawn above the listed ones.
    """
    out = [_check_id(i) for i in ids]
    if len(set(out)) != len(out):
        raise ValueError("duplicate ids in layer order")
    return out
