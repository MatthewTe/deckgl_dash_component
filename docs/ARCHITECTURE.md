# Architecture

## How Dash and the component talk

```
Python                               Browser (dash-renderer)              DeckMap (React)
DeckMap(id="map", layers={...})  ->  layout JSON                    ->    props
@callback(Output("map","layers"))
  return layer_ops.update(...)   ->  Patch applied to the store     ->    full `layers` dict
                                                                          setProps({clickInfo})
@callback(Input("map","clickInfo")) <- POST /_dash-update-component <-
```

- Everything crossing the boundary is JSON: layers are declarative specs, turned into deck.gl
  objects in the browser by a **closed registry** of layer types (`src/ts/layers/`).
- A `Patch` is applied in the browser, so the component always receives the complete
  `layers` dict. The Patch saves network bytes. The layer cache (below) saves the work.
- Every `setProps` can become a request (one per callback that uses the prop as Input), so
  events are opt-in and rate-limited (`src/ts/events.ts`).

## Source layout

| Path | |
|---|---|
| `src/ts/components/DeckMap.tsx` | The component. Its `Props` type **is the Python API** (`dash-generate-components` writes `DeckMap.py` from it). |
| `src/ts/cache.ts` | Reconciliation: `layers` + `layerOrder` -> ordered deck.gl layers, reusing sources. Pure, unit-tested. |
| `src/ts/layers/*.ts` | One module per layer type (`LayerType`: `validate`, `sourceKey`, `makeSource`, `build`, `sanitizePick`), plus `registry.ts`. |
| `src/ts/layers/rasterStyle.ts` | Declarative raster style -> deck.gl-raster GPU pipeline; styled COG tile loading. |
| `src/ts/status.ts` | Per-layer status, coalesced and flushed asynchronously. |
| `src/ts/events.ts` | Pick sanitizing, rounding, throttle. |
| `src/ts/ops.ts` | Clientside Patch builders (`window.dash_deckgl_map.ops`). |
| `src/ts/testHook.ts` | `window.__dashDeckMaps[id]` debug/test API. |
| `dash_deckgl_map/builders.py` | Typed Python layer builders (validation, snake_case -> camelCase). |
| `dash_deckgl_map/layer_ops.py` | Python Patch helpers. |
| `dash_deckgl_map/data_server.py` | Flask route serving in-memory data by URL. |
| `dash_deckgl_map/colormaps.py` | Colormap names and stops (`colormaps.json`, sampled from deck.gl-raster's sprite). |

## The layer cache

deck.gl matches layers by `id` and compares props with `===`, but Dash hands the component
freshly deserialized JSON on every update. Without care, every opacity change would look
like new data and reload every tile. `reconcile()` keeps a `Map<id, entry>` across renders:

| What changed in a layer's spec | Result |
|---|---|
| nothing | same deck.gl layer instance |
| non-source fields (opacity, colors, style uniforms...) | new layer instance, same source object, no reload |
| source fields (`sourceKey`) | new source, data reloads |

Each layer type defines its `sourceKey` (which fields are "the data") and `makeSource`
(the object handed to deck.gl, cached per id). Build errors are caught per layer, so a bad
spec only fails that layer (`layerStatus[id] = error`).

`layers` is a dict, so order is insertion order. `resolveOrder()` draws ids listed in
`layerOrder` first (bottom), then the rest in insertion order. Integer-like ids are rejected,
because JavaScript would sort them first.

## Raster styling

Without `style`, `COGLayer` uses deck.gl-raster's inferred pipeline (unsigned ints only).
With `style`, `cog`/`mosaic` use a custom `getTileData` that uploads the selected bands as
raw `rgba32float` (file-masked pixels as NaN), and a `renderTile` pipeline of shader
modules: nodata discard (`DeckMapNodata`), `LinearRescale`, `Colormap`. Style uniforms
change through `updateTriggers.renderTile`, which re-runs the sublayers without refetching.
`multi-cog` uses `MultiCOGLayer`'s own `renderPipeline`. It normalizes uint8/uint16 to 0-1,
so rescale/nodata are scaled by the data type. The type is only known after the headers
load, so the layer asks to be rebuilt then (`BuildContext.rebuild`, same source).

The colormap sprite (16 KB PNG) is inlined in the bundle and uploaded once per GPU device.

## Camera

The live camera is local React state. deck.gl emits ~60 updates/s while dragging, and Dash
gets a debounced, rounded summary. Python moves the camera with `viewState` or `fitBounds`.
The **echo guard** ignores a `viewState` prop equal to the one the component just reported.
A programmatic move is protected from deck.gl's controller, which can report a stale camera
while it initializes. `fitBounds` waits for deck.gl's `onLoad`, so the canvas size is known.

## Adding a layer type

1. `src/ts/layers/<type>.ts`: export a `LayerType`. Define `sourceKey`/`makeSource`
   carefully, because they decide what reloads. Report status through `ctx.setStatus('ready')`
   (or `readyOnBuild`) and tile failures through `ctx.tileError`.
2. Register it in `src/ts/layers/registry.ts`.
3. Add a builder to `dash_deckgl_map/builders.py`, export it in `__init__.py`, and add
   unit tests in `tests/unit_py/test_builders.py`.
4. Add fixtures (extend `scripts/make_fixtures.py`), a render/pick UI test, and a scene in
   `tests/ui/test_screenshots.py`; run `make update-baselines`.
5. Document it in `docs/LAYERS.md` and `CHANGELOG.md`.

## Build gotchas (webpack)

| Symptom | Cause | Fix |
|---|---|---|
| `Multiple chunks emit assets to the same filename` | the decoder Web Worker is its own entry chunk | `filename` function names it separately |
| `Decoder worker failed: document is not defined` | `WebpackDashDynamicImport` injects `document.currentScript` into every chunk | plugin not used; `publicPath: 'auto'` |
| `Decoder worker failed: window is not defined` | `output.library` of type `window` also applied to the worker | library set on the main entry only |
| Worker/wasm 404 from Dash | Dash serves only files in `_js_dist` | `__init__.py` registers every emitted `.js`/`.wasm` |
| Every `.map` emitted twice | `devtool` plus `SourceMapDevToolPlugin` | `devtool: false` |
| `Failed to construct 'URL'` | deck.gl-raster needs absolute URLs | `absoluteUrl()` resolves relative URLs against the page |

## Errors and the Dash debug overlay

Dash has no public API for a component to report an error to the debug overlay without
throwing during render, which would blank the whole map. Layer errors therefore go to
`layerStatus` and the browser console (`DeckMap: layer "<id>" ...`), and the map keeps
working.

## Testing

- `tests/unit_js` (Vitest): cache/reconcile, order, events, status, ops.
- `tests/unit_py`: builders, `layer_ops` Patch wire format, `DataServer`, colormaps.
- `tests/ui` (pytest + Playwright, headless Chromium + SwiftShader): one Dash app per test,
  with fixtures served by the app itself (range requests via Flask's `send_file`). Tests read
  state through the debug hook, check pixels at projected lon/lat positions, and record all
  requests to assert on traffic. Screenshot baselines (`tests/ui/baselines/`) only run in the
  pinned Playwright Docker image (`make test-ui-docker`, CI).
