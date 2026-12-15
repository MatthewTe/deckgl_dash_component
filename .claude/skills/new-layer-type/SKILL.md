---
name: new-layer-type
description: Add or change a DeckMap layer type: a JSON `type` mapped to a deck.gl layer in src/ts/layers/, with its registry entry, Python builder, tests and docs. Use when adding a layer type, adding fields or options to an existing one, or wrapping another deck.gl / deck.gl-raster layer.
---

# Adding a layer type

A layer type turns one plain-JSON spec (`{type, id, ...}` from Python) into a deck.gl layer.
The component (`src/ts/components/DeckMap.tsx`) never changes for a new type: everything lives
in one module plus its Python builder. Read `src/ts/types.ts` (`LayerType`, `BuildContext`)
and the nearest existing layer before writing anything:

| Wrapping | Model on |
|---|---|
| One URL or inline data, loaded once | `geojson.ts`, `scatter.ts` |
| A tiled source (XYZ template, `TileLayer`) | `xyzRaster.ts`, `mvt.ts` |
| deck.gl-raster, GPU styling | `cog.ts`, `rasterStyle.ts` |
| Item list loaded asynchronously, with side effects once per source | `mosaic.ts`, `mosaicItems.ts` |
| Arrow / GeoArrow data, one sublayer per record batch, accessors from columns | `geoarrow/layerType.ts`, `geoarrow/arrowLayer.ts` |

## The source

The leading idea is the **source**: the data a spec reads (URL, inline data, item list),
separate from how it is drawn (colors, opacity, style uniforms). `reconcile()` in
`src/ts/cache.ts` keeps one cache entry per layer id. While `sourceKey(spec)` stays equal, it
reuses the object `makeSource` returned, so deck.gl keeps its loaded data and only the layer
props change. This contract is what keeps a slider from reloading tiles.

- `sourceKey` covers **everything `makeSource` reads, and nothing else**. Missing a field
  gives stale data when that field changes. An extra field (e.g. a color) refetches on every
  style change, which the traffic tests catch.
- `makeSource` is pure and synchronous apart from starting a promise. It gets no `ctx`, so
  it reports nothing.
- Resolve URLs there with `absoluteUrl()` (`common.ts`). deck.gl-raster rejects relative URLs,
  and XYZ `{z}` templates survive it.
- A promise started in `makeSource` needs `.catch(() => undefined)`, with the real error
  reported from `build` (see the status rules below).

## Steps

1. **Module `src/ts/layers/<type>.ts`.** Export a `XxxSpec extends BaseLayerSpec` with a
   literal `type` and camelCase optional fields. Then export `const xxx: LayerType<XxxSpec>`:
   - `type`: the JSON name, kebab-case (`xyz-raster`).
   - `validate(spec)`: throw `Error`s with messages naming the type and field. Exactly-one-of
     rules belong here too (see `geojson`, `mosaic`). A throw fails only this layer: it
     becomes `layerStatus[id] = error`, and the other layers keep rendering.
   - `sourceKey`, `makeSource`: see the source section.
   - `build(spec, source, base, ctx)`: return `new SomeLayer({...base, ...})`.
     - Spread `base` first. It carries `id`, `opacity`, `visible` and `pickable`; leave
       them alone.
     - Forward optional pass-through props with `pick(spec, [...])`. Use `TILE_KEYS` for
       tiled layers.
     - `build` runs on every spec change, so keep it cheap: no fetches, no allocations
       that belong to the source.
   - `readyOnBuild(spec)` when nothing loads (inline data). Otherwise call
     `ctx.setStatus('ready')` from the layer's load callback (`onDataLoad`,
     `onViewportLoad`).
   - `sanitizePick(info, spec)`: plain JSON only (`properties`, `featureId`, `index`, `tile`),
     with no typed arrays or class instances. Keep it small, because hover can send it
     10 times a second.
   - Done when `npx tsc --noEmit` and `npm run lint` are clean.
2. **Register** it in `src/ts/layers/registry.ts`. Done when
   `REGISTRY['<type>']` exists.
3. **Python builder** in `dash_deckgl_map/builders.py`.
   - Subclass `LayerSpec`, with `type = "<type>"` and keyword-only snake_case args
     defaulting to `None`. `_clean` converts them to camelCase and drops the `None`s.
   - Validate eagerly with the same rules as `validate`, reusing `_check_color`,
     `_check_range`, `_check_bbox` and `_check_positive_int`. The JS `validate` stays the
     authority, because users can also pass raw dicts.
   - Write a docstring with an Args section; it is the user-facing reference.
   - Export the class in `__all__` in both `builders.py` and `dash_deckgl_map/__init__.py`.
   - Done when the builder's output dict uses exactly the camelCase keys the TS spec reads.
4. **Tests.** Done when each item below exists and passes.
   - `tests/unit_py/test_builders.py`: camelCase output, and every validation error.
   - `tests/unit_js/`: a Vitest file for any pure helper (parsing, mapping), as in
     `mosaicItems.test.ts`.
   - **Fixtures**: extend `scripts/make_fixtures.py`, run `uv run python scripts/make_fixtures.py`,
     and confirm `git status tests/fixtures` shows only your new files. Fixtures are tiny,
     flat colors inside lon 10–11 / lat 45–46, served by the app at `/fixtures/<path>`
     with range requests (`tests/ui/conftest.py`).
   - **UI test** (`tests/ui/test_<group>.py`):
     - Build with `map_app(make_app, [layer])`, then `m.wait_status(id)` and `m.wait_idle()`.
     - Check pixels with `assert_color(m.pixel_at(lon, lat), rgb)`.
     - Add a click test when the type is pickable.
     - Add an error test: a bad URL must fail only this layer.
     - Add a **traffic** test: a non-source change sends no `traffic.data(mark)` requests
       and leaves `m.source_creations()` unchanged.
   - **Screenshot**: add a scene to `SCENES` in `tests/ui/test_screenshots.py`, then run
     `DOCKER_CONTEXT=desktop-linux make update-baselines`. Every existing baseline must
     stay byte-identical (`git status tests/ui/baselines` shows only the new PNG). Look
     at the new PNG before accepting it.
5. **Docs.**
   - In `docs/LAYERS.md`, add a row to the type table, with its **source fields** column,
     plus a section with an example and its options.
   - Add an entry under `## [Unreleased]` in `CHANGELOG.md`.
   - Done when `make lint`, `npm test`, `uv run pytest tests -q` and
     `DOCKER_CONTEXT=desktop-linux make test-ui-docker` all pass.

## Status, errors and side effects

`layerStatus` and the test harness depend on every layer settling, which means reaching
`ready` or `error`. A layer stuck in `loading` hangs `wait_status`, and one that never
`isLoaded` hangs `wait_idle` unless it is in `error`.

| Situation | Report with |
|---|---|
| Invalid spec, or an exception in `build` | throw; the cache isolates it per layer |
| Data loaded for the current view | `ctx.setStatus('ready')` |
| Whole source failed asynchronously | `ctx.setStatus('error', message)`; deck.gl's `onError` is also mapped to the root layer id |
| One tile or item failed, layer still usable | `ctx.tileError(err)` (counted in `tileErrors`) |
| Bounds known (for `zoomToSource`) | `ctx.setBounds([w, s, e, n])`. The component flies at most once per source. |
| Props depend on metadata the source loads later | `ctx.rebuild()` once it arrives (`multiCog.ts`) |

Side effects tied to a source, such as `.then` handlers on its promise, must attach **once per
source**, not once per build. Guard them with a module-level `WeakSet` of source objects, as
`watchItems` does in `mosaic.ts`.

## deck.gl and deck.gl-raster gotchas

- **Accessors don't diff by value.** When a prop's output changes but its function
  identity doesn't (e.g. `renderTile` reading a new style), set `updateTriggers`, as
  `cog.ts` does with `updateTriggers: {renderTile: JSON.stringify(style)}`. Without it the
  change is silently ignored.
- **Sublayer ids**: a composite or tiled layer's sublayers get their ids from
  `subLayerProps`. Spread `subLayerProps` first in `renderSource`/`renderSubLayers`, and give
  each extra sublayer its own id suffix.
- **GPU resources** you create (custom `getTileData` textures) are yours to destroy in
  `onTileUnload` (`destroyStyledTile`). Colormap textures are per device and created
  asynchronously: `ensureColormapTexture(device).then(() => ctx.rebuild())` (`multiCog.ts`).
- **Unstyled COGs only support uint data.** Anything float or signed goes through the styled
  path in `rasterStyle.ts`.
- **Typing**: deck.gl-raster's generic props often need `as never` casts at the call site
  (existing pattern). Keep them local to the call and the spec types strict.
- **Dependencies**: import only from packages listed in `package.json`, pinned exactly. If
  you import a transitive package (e.g. `@developmentseed/geotiff` for
  `PerOriginSemaphore`), add it at the installed version with `npm install --save-exact`.
  Record any version bump in the CHANGELOG and re-run the screenshot suite.
- **The spec is JSON from Python**: no functions, no class instances. Colors are
  `[r, g, b(, a)]` 0–255, bounds are `[w, s, e, n]` WGS84, and everything is camelCase. An
  option that needs behaviour (a callback, a formatter) becomes a declarative field
  interpreted in TS.
- Layer ids (non-empty, not integer-like, no `__` prefix) are checked by `LayerSpec` and the
  JS `ops`, so a type never checks them.
