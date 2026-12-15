# Layer types

Every layer is a small JSON dict with a `type` and an `id`, stored in the map's `layers`
dict under that id. Build them with the Python helpers (they validate in Python and convert
`snake_case` arguments to the `camelCase` keys the component reads) or write the dicts
yourself.

```python
from dash_deckgl_map import CogLayer, layer_ops
layers = layer_ops.to_dict([CogLayer(id="dem", url="...")])   # {"dem": {...}}
```

**What reloads data.** Each type has *source fields*. Changing them reloads that layer's
data; changing any other field (opacity, colors, style, visibility...) is applied to the
loaded data.

| Type | Builder | Source fields |
|---|---|---|
| `cog` | `CogLayer` | `url`, `style.band`/`style.bands` |
| `multi-cog` | `MultiCogLayer` | `urls` |
| `mosaic` | `MosaicLayer` | `items`, `style.band`/`style.bands` |
| `geojson` | `GeoJsonLayer` | `url` / `data` |
| `mvt` | `MvtLayer` | `url` |
| `scatter` | `ScatterLayer` | `url` / `data` |
| `xyz-raster` | `XyzRasterLayer` | `url` |

## Fields on every type

| Field | Default | |
|---|---|---|
| `id` | required | Unique. Not integer-like (`"1"`), not starting with `__`. |
| `opacity` | 1 | 0-1 |
| `visible` | True | Hidden layers keep their loaded data. |
| `pickable` | True | Whether clicks/hovers report this layer. |
| `attribution` | | Shown in the attribution box while visible. |

URLs may be absolute or relative to the page (`/assets/x.tif`, a Flask route).

## `cog`: Cloud-Optimized GeoTIFF

```python
CogLayer(id="s2", url="https://.../TCI.tif", zoom_to_source=True)
CogLayer(id="dem", url=".../dem.tif", style=RasterStyle(rescale=(0, 3000), colormap="terrain"))
CogLayer(id="nir", url=".../stack.tif", style=RasterStyle(band=4, rescale=(0, 5000)))
```

The browser reads the header, then range-requests only the tiles in view; the server must
allow CORS and HTTP range requests (S3, GCS, most static servers do).

- **Without `style`**, deck.gl-raster interprets the file itself: RGB(A), grayscale,
  palette. **Unsigned-integer data only.**
- **With `style`**, raw values are uploaded and styled on the GPU; every numeric type
  works (int, uint, float). See [Raster style](#raster-style).
- `zoom_to_source`: fly to the raster's bounds when its header loads (once per source).
- `max_requests`, `debounce_time`: tile loading tuning.

Only EPSG codes proj4 ships (4326, 4269, 3857, UTM zones) are resolved offline; other CRSs
are looked up once on epsg.io.

## `multi-cog`: one scene, one COG per band

```python
MultiCogLayer(
    id="false-color",
    urls={"nir": ".../B08.tif", "red": ".../B04.tif", "green": ".../B03.tif"},
    composite={"r": "nir", "g": "red", "b": "green"},
    style=RasterStyle(rescale=(0, 4000)),
)
```

- `composite` maps output channels to band names; `{"r": name}` alone renders one band
  (combine with `style.colormap`).
- Files must share CRS and extent; resolutions may differ.
- `style` supports `rescale`, `nodata`, `colormap` (not `band`/`bands`; use `composite`).
- `resampling`: `"linear"` (default) or `"nearest"`.

## `mosaic`: many COGs as one layer

```python
MosaicLayer(id="stac", items=[{"url": ".../a.tif", "bbox": [w, s, e, n]}, ...])
```

Only items whose `bbox` intersects the view are opened. An optional `style` applies to every
item. Good for STAC search results: send item URLs and bboxes, not data.

## `geojson`

```python
GeoJsonLayer(id="aoi", url="/assets/aoi.geojson", filled=False, line_color=[255, 0, 0])
GeoJsonLayer(id="sel", data=small_feature_collection)
```

- `url` (fetched and parsed by the browser) or `data` (inline; anything with
  `__geo_interface__` works). Keep inline data small: it travels in the layout or callback
  response. For data computed in Python, use [`DataServer`](CALLBACK_PATTERNS.md#3-large-data-computed-in-python-dataserver).
- `fill_color`, `line_color`, `highlight_color`: `[r, g, b]` or `[r, g, b, a]` (0-255).
- `line_width_pixels` (2), `point_radius_pixels` (6), `filled`, `stroked` (True).
- `auto_highlight` (True): hover highlight on the GPU, no Dash traffic.
- Clicks report `properties` and `featureId`.
- A filled polygon on top catches every click; use `filled=False` for outlines over
  rasters.

## `mvt`: vector tiles

```python
MvtLayer(id="parcels", url="https://tiles.example.com/parcels/{z}/{x}/{y}.pbf", max_zoom=14)
```

For vector data too big for one GeoJSON file. Same styling as `geojson`, plus `min_zoom`,
`max_zoom` (zoom range the tiles exist for; the layer over-zooms beyond it) and
`unique_id_property`. Clicks report `properties` and `tile`.

## `scatter`: points

```python
ScatterLayer(id="pts", data={"lon": [...], "lat": [...], "name": [...]}, radius_pixels=4)
ScatterLayer(id="pts", url=data_server.register("pts", columns))
```

- `data`: columnar dict (compact, preferred) or list of records; or `url` returning either
  as JSON. `lon_field`/`lat_field` (default `lon`/`lat`).
- `fill_color`, `line_color`, `highlight_color`, `radius_pixels` (5), `stroked`,
  `line_width_pixels`, `auto_highlight`.
- Clicks report the point's record as `properties` and its `index`.

## `xyz-raster`: tiled raster overlay

```python
XyzRasterLayer(id="hillshade", url="https://tiles.example.com/hs/{z}/{x}/{y}.png", opacity=0.6)
```

PNG/JPEG/WebP tiles from a tile server. `tile_size` (256), `min_zoom`, `max_zoom`. Failed
tiles are counted in `layerStatus[id].tileErrors` without failing the layer.

## Raster style

`RasterStyle` (or a plain dict with camelCase keys) for `cog`, `mosaic` and, partly,
`multi-cog`:

| Field | | GPU-only change? |
|---|---|---|
| `band` | 1-based band to render (single band). Default 1. | no, reloads tiles |
| `bands` | three 1-based bands for r, g, b (`cog`, `mosaic`) | no, reloads tiles |
| `rescale` | `(min, max)` in **data units** mapped to 0-1. Default: full range of integer types; **set it for float data**. | yes |
| `colormap` | one of `dash_deckgl_map.COLORMAPS` (matplotlib/rio-tiler names); single band | yes |
| `colormap_reversed` | | yes |
| `nodata` | value (data units) drawn transparent, in addition to the file's mask/nodata | yes |

"GPU-only" changes redraw loaded tiles without fetching anything; drive them from clientside
callbacks for fully local interaction (see CALLBACK_PATTERNS.md).

Legends: `colormap_stops(name, n)` returns `n` hex colors sampled from the same sprite the
GPU uses, for a CSS gradient or a Dash legend component.

## Status

With `"layerStatus"` in `enableEvents`, the map writes
`layerStatus = {id: {"state": "loading" | "ready" | "error", "message"?, "tileErrors"?}}`.

- `loading` when a layer's source is new, `ready` when its data for the current view has
  loaded, `error` (with `message`) when its source fails. A failed layer never affects
  other layers.
- A hidden layer reports `ready` without loading anything, because there is nothing in view
  to load.
- Individual failed tiles are counted in `tileErrors`.
