"""Colormap names and colors, matching what the GPU draws.

``colormaps.json`` is sampled from deck.gl-raster's colormap sprite by
``scripts/make_colormaps.py``, so legends built with ``colormap_stops`` match
the rendered raster exactly. Legends are drawn with ordinary Dash components,
for example a CSS gradient::

    stops = colormap_stops("viridis", 5)
    html.Div(style={"background": f"linear-gradient(to right, {', '.join(stops)})"})
"""

from __future__ import annotations

import json
from pathlib import Path

__all__ = ["COLORMAPS", "colormap_stops"]

_DATA: dict[str, list[str]] = json.loads((Path(__file__).with_name("colormaps.json")).read_text())

#: Colormap names accepted by ``RasterStyle(colormap=...)``.
COLORMAPS: tuple[str, ...] = tuple(sorted(_DATA))


def _hex_to_rgb(h: str) -> tuple[int, int, int]:
    return int(h[1:3], 16), int(h[3:5], 16), int(h[5:7], 16)


def colormap_stops(name: str, n: int = 11, reversed: bool = False) -> list[str]:
    """``n`` evenly spaced colors (``#rrggbb``) from low to high values."""
    if name not in _DATA:
        raise ValueError(f"unknown colormap {name!r}; see dash_deckgl_map.COLORMAPS")
    if n < 2:
        raise ValueError("n must be >= 2")
    base = _DATA[name][::-1] if reversed else _DATA[name]
    last = len(base) - 1
    out = []
    for i in range(n):
        t = i * last / (n - 1)
        lo = int(t)
        hi = min(lo + 1, last)
        f = t - lo
        a, b = _hex_to_rgb(base[lo]), _hex_to_rgb(base[hi])
        r, g, bl = (round(a[k] + (b[k] - a[k]) * f) for k in range(3))
        out.append(f"#{r:02x}{g:02x}{bl:02x}")
    return out
