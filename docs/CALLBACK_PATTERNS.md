# Callback patterns

Every Dash callback is an HTTP request with JSON in and out, and the browser applies the
response. DeckMap is designed so that most map changes send a few hundred bytes or nothing
at all. Pick the cheapest pattern that works:

| Change | Pattern | Network cost |
|---|---|---|
| Slider/toggle/dropdown that only affects the map | [clientside `ops`](#1-clientside-ops-zero-round-trips) | none |
| Change that needs Python (database, permissions, computation) | [server `layer_ops` Patch](#2-server-callbacks-layer_ops-patches) | one request, ~100-300 B response |
| Large data computed in Python | [`DataServer`](#3-large-data-computed-in-python-dataserver) + Patch | small response; data fetched once by the browser, cacheable |
| Reading map interaction in Python | [events](#4-events) | one request per event (rate-limited) |

Never return the full `layers` dict from a callback to change one layer: it resends every
layer's spec, inline data included. Return a Patch.

## 1. Clientside `ops`: zero round-trips

`window.dash_deckgl_map.ops` builds Dash Patch objects in the browser, with the same
operations as the Python helpers:

```python
app.clientside_callback(
    "(v) => dash_deckgl_map.ops.update('dem', {opacity: v})",
    Output("map", "layers"), Input("opacity", "value"), prevent_initial_call=True,
)

# Several operations in one Patch:
app.clientside_callback(
    """(visible) => {
        const p = dash_deckgl_map.ops.patch();
        for (const id of ['dem', 'rivers']) p.update(id, {visible: visible.includes(id)});
        return p.build();
    }""",
    Output("map", "layers"), Input("toggles", "value"), prevent_initial_call=True,
)
```

| JS | Python equivalent |
|---|---|
| `ops.add(layerDict)` | `layer_ops.add(layer)` |
| `ops.update(id, {field: value})` | `layer_ops.update(id, field=value)` |
| `ops.unset(id, ['field'])` | `layer_ops.update(id, unset=["field"])` |
| `ops.remove(id)` | `layer_ops.remove(id)` |
| `ops.patch()...build()` | `patch=` chaining |

Raster `style` changes (`rescale`, `colormap`, `nodata`) are GPU uniforms. Drive them
clientside and nothing is fetched or sent:

```python
app.clientside_callback(
    "(max, cmap) => dash_deckgl_map.ops.update('dem', {style: {rescale: [0, max], colormap: cmap}})",
    Output("map", "layers"), Input("max", "value"), Input("cmap", "value"),
    prevent_initial_call=True,
)
```

Note: `update(id, {style: {...}})` replaces the whole style dict, so send all its fields.

Python callbacks that use `State("map", "layers")` still see the current value, because
Patches update the Dash store.

## 2. Server callbacks: `layer_ops` Patches

```python
from dash_deckgl_map import CogLayer, layer_ops

@callback(Output("map", "layers"), Input("scene", "value"))
def show_scene(scene_id):
    url = lookup_cog_url(scene_id)          # needs Python
    return layer_ops.add(CogLayer(id="scene", url=url, zoom_to_source=True))

@callback(Output("map", "layers", allow_duplicate=True), Input("clear", "n_clicks"),
          prevent_initial_call=True)
def clear(_):
    p = layer_ops.remove("scene")
    return layer_ops.remove("overlay", patch=p)     # one response, two operations
```

- `add(layer)` adds or replaces by id. Replacing with the same source keeps loaded data.
- `update(id, **fields)` sends only those fields (snake_case or camelCase).
- `remove(id)` deletes one layer.
- `reorder([ids])` returns a list for `Output("map", "layerOrder")`. Layers not listed are
  drawn on top, so adds and removes never need `layerOrder`.
- Several callbacks writing `layers` need `allow_duplicate=True` (standard Dash).

Measured in the test suite (`tests/ui/test_traffic.py`, `test_layer_ops.py`): an opacity or
color update response is under 300 bytes, whatever the number of layers.

## 3. Large data computed in Python: `DataServer`

A GeoJSON returned in a callback travels inside the JSON response and stays in the Dash
store. Serve it by URL instead:

```python
from dash_deckgl_map import DataServer, GeoJsonLayer, layer_ops

data_server = DataServer(app)          # once, at startup

@callback(Output("map", "layers"), Input("run", "n_clicks"), prevent_initial_call=True)
def run(_):
    gdf = analysis()                                  # GeoDataFrame, dict, shapely...
    url = data_server.register("result", gdf)         # '/_deckmap-data/result?v=3f2a...'
    return layer_ops.add(GeoJsonLayer(id="result", url=url))
```

- The URL includes a content hash: registering new data under the same key gives a new URL,
  so the layer reloads; registering identical data gives the same URL, so nothing reloads.
- Responses carry `ETag` and `Cache-Control`, so the browser caches them.
- Works with `ScatterLayer(url=...)` (columnar JSON) too.
- **Multiple worker processes** (`gunicorn -w 4`): the default store is per-process memory.
  Pass a shared `store=` (any `MutableMapping[str, bytes]`, e.g. Redis- or disk-backed).
- **Per-user data**: use per-session keys (e.g. include a session id), and `unregister` old
  keys.

## 4. Events

Nothing is sent unless listed in `enableEvents`:

| Event | Prop | Rate | Typical size |
|---|---|---|---|
| `"click"` | `clickInfo` | per click | ~150-300 B |
| `"hover"` | `hoverInfo` | ≤ 1 per `hoverThrottleMs` (100), duplicates dropped | ~150-300 B |
| `"viewState"` | `viewState` | once per camera move, after `viewStateDebounceMs` (250) | ~90 B |
| `"layerStatus"` | `layerStatus` | on state changes only | small |

Each update is one request *per callback using that prop as Input*; with no such callback
there is no request.

- Payloads are plain JSON: `{layerId, coordinate: [lon, lat], pixel, sourceLayerId?, tile?,
  properties?, featureId?, index?}`. `layerId` is your layer id, or `None` on empty map.
- Coordinates are rounded to 6 decimals (~0.1 m).
- Hover highlighting (`auto_highlight`) runs on the GPU. Enable `"hover"` only if Python needs
  hover data.

### Moving the camera from Python

```python
@callback(Output("map", "viewState"), Input("go", "n_clicks"))
def go(_):
    return {"longitude": 10, "latitude": 45, "zoom": 9, "transitionDuration": 1000}

@callback(Output("map", "fitBounds"), Input("zoom-to", "n_clicks"))
def zoom_to(_):
    return [west, south, east, north]
```

The live camera stays in the browser, so dragging never waits for Python. When the component
reports `viewState`, Dash writes it back into the prop; the component recognizes that echo
and ignores it. `fitBounds` resets itself to `None` after it is applied, so the same bounds
can be sent again.
