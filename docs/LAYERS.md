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
| `mosaic` | `MosaicLayer` | `items` / `stacUrl` / `vrtUrl`, `concurrency`, `style.band`/`style.bands` |
| `geojson` | `GeoJsonLayer` | `url` / `data` |
| `mvt` | `MvtLayer` | `url` |
| `scatter` | `ScatterLayer` | `url` / `data` |
| `xyz-raster` | `XyzRasterLayer` | `url` |
| `geoarrow-scatter` | `GeoArrowScatterLayer` | `url`, `format`, `geometryColumn` |
| `geoarrow-path` | `GeoArrowPathLayer` | `url`, `format`, `geometryColumn` |
| `geoarrow-polygon` | `GeoArrowPolygonLayer` | `url`, `format`, `geometryColumn` |
| `geoarrow-solid-polygon` | `GeoArrowSolidPolygonLayer` | `url`, `format`, `geometryColumn` |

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

Give the items in exactly one of three ways:

```python
# Inline: fine for tens of items.
MosaicLayer(id="tiles", items=[{"url": ".../a.tif", "bbox": [w, s, e, n]}, ...])

# STAC: the browser fetches the ItemCollection, so the item list never passes through Dash.
MosaicLayer(
    id="s2",
    stac_url="https://earth-search.aws.element84.com/v1/search"
             "?collections=sentinel-2-l2a&bbox=33,16,34,17&limit=50",
    stac_asset="visual",          # which asset of each item to draw (default "visual")
    zoom_to_source=True,
)

# GDAL VRT mosaic (gdalbuildvrt): source files and footprints read from the VRT.
MosaicLayer(id="ortho", vrt_url="https://example.com/ortho/mosaic.vrt")
```

Only items whose bbox intersects the view are opened. An optional `style` applies to every
item.

| Option | |
|---|---|
| `items` | `[{url, bbox: [w, s, e, n], id?}]`. `id` defaults to the URL. |
| `stac_url` | GET URL returning a STAC ItemCollection: a `/search?...` URL or a static `items.json`. Relative asset hrefs resolve against the page URL. `rel: "next"` GET links are followed. |
| `stac_asset` | Asset key to draw (default `"visual"`). Items without it, or without a bbox, are skipped, with one console warning. |
| `stac_max_items` | Stop following pages after this many items (default 500). |
| `vrt_url` | GDAL VRT. Each source file is drawn with its own georeferencing, placed by its `DstRect`. `SrcRect`, scaling, warped VRTs and derived bands are not supported. |
| `extent` | `[w, s, e, n]`. Only items overlapping it are loaded. Overlapping items draw in full and are not clipped. |
| `min_zoom`, `max_zoom` | Zoom range in which items are loaded. |
| `max_cache_size` | Number of opened item sources to keep. |
| `max_requests` | Cap on item opens in flight. Items that leave the view are aborted. |
| `concurrency` | HTTP requests per origin for this layer. The default is 6, shared by all layers. |
| `zoom_to_source` | Fly to the items' combined bounds once they are known. |

Source fields (changing them reloads): the item source (`items` / `stac_url` + `stac_asset` +
`stac_max_items` / `vrt_url`), `concurrency`, `style.band`/`style.bands`. Everything else,
`extent` and the zoom limits included, applies without refetching the item list.

STAC limits: POST searches (CQL2 bodies) and per-request auth headers are not supported, and
the STAC API must allow CORS. A failed item list (HTTP error, bad JSON or VRT) puts the layer in
`error` with the message. A failed item counts in `tileErrors`.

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

## GeoArrow layers: large vector data on the GPU

```python
GeoArrowScatterLayer(id="sensors", url="/data/sensors.arrow", fill_color="color", radius=3)
GeoArrowPathLayer(id="roads", url="/api/roads?bbox=10,45,11,46", color=[40, 40, 40], width=1)
GeoArrowPolygonLayer(id="parcels", url="https://example.com/parcels.parquet", fill_color="color")
GeoArrowSolidPolygonLayer(id="buildings", url="/data/buildings.parquet", extruded=True,
                          elevation="height")
```

Built on [deck.gl-geoarrow](https://github.com/geoarrow/deck.gl-geoarrow). The browser fetches
the URL and hands the Arrow columns to the GPU without building a JS object per feature, which
makes these the layers for hundreds of thousands of features. Each type draws one geometry
family:

| Layer | Geometry |
|---|---|
| `GeoArrowScatterLayer` | Point, MultiPoint |
| `GeoArrowPathLayer` | LineString, MultiLineString |
| `GeoArrowPolygonLayer` | Polygon, MultiPolygon: fill and outline |
| `GeoArrowSolidPolygonLayer` | Polygon, MultiPolygon: fill only, fastest; optional extrusion |

**Data.** `url` returns one of:

- **Arrow IPC**, file or stream format (`pa.ipc.new_file` / `new_stream`). Record batches
  are drawn as they come; a multi-batch stream needs no concatenation. **Buffers must be
  uncompressed**, because no IPC compression codecs are bundled. HTTP `Content-Encoding:
  gzip`/`br` is fine.
- **GeoParquet**, read in the browser by parquet-wasm. Its 5 MB `.wasm` (1.7 MB gzipped) is
  downloaded only when the first Parquet layer loads, and pages using only Arrow never fetch
  it. Any Parquet compression works.

The format is detected from the content (`PAR1` magic). Force it with
`format="arrow" | "parquet"`. The URL can be a static file, object storage (CORS required) or
a route in the Dash app: see [Serving Arrow from the Dash app](CALLBACK_PATTERNS.md#5-serving-arrow-from-the-dash-app-eg-postgis).

**Geometry column.** `geometry_column=` picks it. Otherwise it is detected in this order:

1. a field with a `geoarrow.*` (or `geoarrow.wkb` / `ogc.wkb`) extension type;
2. GeoParquet `geo` metadata `primary_column`;
3. a binary column named `geometry`, `geom`, `wkb_geometry` or `the_geom`.

Coordinates must be lon/lat (EPSG:4326). There is no reprojection.

**Encodings.** Native GeoArrow is the fast path: interleaved (`FixedSizeList[2]`) or separated
(struct `x`/`y`, as GeoParquet 1.1 native encoding writes) coordinates, e.g.
`gdf.to_arrow(geometry_encoding="geoarrow")`, `to_parquet(geometry_encoding="geoarrow")` or
`ogr2ogr -lco GEOMETRY_ENCODING=GEOARROW`.

> **WKB is decoded in the browser.** WKB geometry (GeoParquet's default, PostGIS
> `ST_AsBinary`, geopandas `to_parquet()` defaults) is converted to GeoArrow by a small
> TypeScript decoder when the data loads. Things to be aware of:
> - It runs **on the main thread, once per load**, with cost proportional to the vertex count:
>   about 25 ms per million vertices on a desktop CPU, slower on low-end devices. Very large
>   WKB datasets briefly block interaction while loading, so serve native GeoArrow for those.
> - **2D only.** Z and M values (ISO or EWKB) are dropped. An EWKB SRID is ignored, not
>   used for reprojection.
> - Point, LineString, Polygon and their Multi* types only. **GeometryCollection, curves and
>   TIN put the layer in `error`.** If any row is a Multi* type, all rows are promoted to it.
> - Null and empty geometries are drawn as nothing; the row still exists for picking indices.
> - The geometry type must match the layer: polygons in a `GeoArrowScatterLayer` is an error.

**Accessors.** Every color and size option takes a **constant** or the **name of an Arrow
column**. The column is passed to the GPU as-is:

| Option | Constant | Column type |
|---|---|---|
| `fill_color`, `line_color`, `color` | `[r, g, b(, a)]` 0-255 | `FixedSizeList<uint8>[3 or 4]` (`pa.list_(pa.uint8(), 4)`) |
| `radius`, `line_width`, `width` (pixels), `elevation` (meters) | number | any float or int column (ints are converted to float64 on the CPU) |

Compute colors in Python, e.g. with `colormap_stops` or matplotlib, and send them as a column.
Switching an accessor between constants and columns, or between columns, redraws without
refetching or re-decoding. A missing or wrongly typed column puts the layer in `error`.

Other options: `filled`, `stroked` (scatter, polygon), `extruded` (polygons), `wireframe`
(solid polygon), `auto_highlight`, `highlight_color`.

**Picking.** Clicks report the row's non-geometry columns as `properties`, and `index` is the
row number across all batches. Int64 values arrive as numbers when they are safe integers,
otherwise as strings. Timestamps arrive as ISO strings, and binary columns are dropped.

**Polygons** are triangulated by earcut in a Web Worker, served by Dash from the package (no
CDN). If workers are unavailable, triangulation falls back to the main thread.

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
