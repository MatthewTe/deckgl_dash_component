"""Regenerate dash_deckgl_map/colormaps.json from deck.gl-raster's sprite.

The browser colors rasters with the colormap sprite shipped in
@developmentseed/deck.gl-raster (one 256x1 row per colormap, alphabetical).
This script samples the same sprite so that Python-side legends
(``colormap_stops``) match the GPU output exactly.

Run after upgrading @developmentseed/deck.gl-raster:

    uv run python scripts/make_colormaps.py
"""

import json
import re
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
GPU = ROOT / "node_modules/@developmentseed/deck.gl-raster/dist/gpu-modules"
OUT = ROOT / "dash_deckgl_map/colormaps.json"
STOPS = 32


def main() -> None:
    names_js = (GPU / "colormap-names.js").read_text()
    pairs = re.findall(r"^\s*([a-z0-9_]+): (\d+),?$", names_js, flags=re.M)
    index = {name: int(i) for name, i in pairs}
    image = Image.open(GPU / "colormaps.png").convert("RGBA")
    width, height = image.size
    if width != 256 or height != len(index):
        raise SystemExit(f"unexpected sprite {image.size} for {len(index)} colormaps")
    out = {}
    for name, row in sorted(index.items(), key=lambda kv: kv[1]):
        stops = []
        for i in range(STOPS):
            x = round(i * (width - 1) / (STOPS - 1))
            r, g, b, _ = image.getpixel((x, row))
            stops.append(f"#{r:02x}{g:02x}{b:02x}")
        out[name] = stops
    OUT.write_text(json.dumps(out, separators=(",", ":")) + "\n")
    print(f"wrote {len(out)} colormaps x {STOPS} stops to {OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
