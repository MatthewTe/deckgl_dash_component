"""Example app: every DeckMap pattern in one page.

    make build
    uv run python examples/app.py      # http://127.0.0.1:8050

Shows (see docs/CALLBACK_PATTERNS.md for the reasoning):
  - raster layers read straight from public Sentinel-2 COGs on S3;
  - clientside callbacks for sliders/toggles: zero server round-trips;
  - server callbacks returning small `layer_ops` Patches;
  - data computed in Python served by URL through `DataServer`;
  - opt-in events (click, debounced viewState) and layerStatus.
Needs internet access for the COGs, the rivers GeoJSON and the basemap.
"""

import json
import random

from dash import Dash, Input, Output, State, callback, dcc, html

from dash_deckgl_map import (
    COLORMAPS,
    CogLayer,
    DataServer,
    DeckMap,
    GeoJsonLayer,
    MultiCogLayer,
    RasterStyle,
    ScatterLayer,
    colormap_stops,
    layer_ops,
)

S2 = (
    "https://sentinel-cogs.s3.us-west-2.amazonaws.com/sentinel-s2-l2a-cogs/"
    "36/Q/WD/2020/7/S2A_36QWD_20200701_0_L2A/"
)
RIVERS = (
    "https://raw.githubusercontent.com/nvkelso/natural-earth-vector/"
    "master/geojson/ne_50m_rivers_lake_centerlines.geojson"
)
SCENE_BOUNDS = [33.0, 16.27, 34.03, 17.26]

LAYERS = [
    CogLayer(
        id="true-color", url=S2 + "TCI.tif", zoom_to_source=True, attribution="Sentinel-2 (ESA)"
    ),
    MultiCogLayer(
        id="false-color",
        urls={"nir": S2 + "B08.tif", "red": S2 + "B04.tif", "green": S2 + "B03.tif"},
        composite={"r": "nir", "g": "red", "b": "green"},
        style=RasterStyle(rescale=(0, 4000)),
        visible=False,
    ),
    CogLayer(
        id="nir",
        url=S2 + "B08.tif",
        style=RasterStyle(rescale=(0, 5000), colormap="viridis"),
        visible=False,
    ),
    GeoJsonLayer(id="rivers", url=RIVERS, line_color=[30, 110, 255, 255], line_width_pixels=3),
]
LABELS = {
    "true-color": "True color (COG)",
    "false-color": "False color NIR/R/G (multi-COG)",
    "nir": "NIR band, styled (COG + style)",
    "rivers": "Rivers (GeoJSON by URL)",
}

app = Dash(__name__, title="DeckMap example")
data_server = DataServer(app)

sidebar = html.Div(
    style={"width": 320, "padding": 12, "fontFamily": "sans-serif", "fontSize": 14},
    children=[
        html.H3("Layers"),
        # Clientside: visibility toggles never call the server.
        dcc.Checklist(
            id="visible",
            options=[{"label": LABELS[k], "value": k} for k in LABELS],
            value=["true-color", "rivers"],
        ),
        html.Label("True color opacity (clientside)"),
        dcc.Slider(id="opacity", min=0, max=1, step=0.05, value=1, marks=None),
        html.Label("NIR rescale max (clientside, no tile refetch)"),
        dcc.Slider(id="rescale", min=1000, max=10000, step=250, value=5000, marks=None),
        html.Label("NIR colormap"),
        dcc.Dropdown(id="colormap", options=list(COLORMAPS), value="viridis", clearable=False),
        html.Div(id="legend", style={"height": 12, "margin": "6px 0"}),
        html.Hr(),
        # Server: these return small Patches.
        html.Button("Rivers on top / bottom", id="reorder", n_clicks=0),
        html.Button("Add random points (DataServer)", id="points", n_clicks=0),
        html.Button("Remove points", id="remove-points", n_clicks=0),
        html.Button("Zoom to scene", id="fit", n_clicks=0),
        html.Hr(),
        html.B("Last click"),
        html.Pre(id="click", style={"whiteSpace": "pre-wrap", "fontSize": 12}),
        html.B("Camera (debounced)"),
        html.Pre(id="camera", style={"fontSize": 12}),
        html.B("Layer status"),
        html.Pre(id="status", style={"fontSize": 12}),
    ],
)

app.layout = html.Div(
    style={"display": "flex", "height": "100vh", "margin": 0},
    children=[
        sidebar,
        DeckMap(
            id="map",
            layers=layer_ops.to_dict(LAYERS),
            basemap="osm",
            initialViewState={"longitude": 33.5, "latitude": 16.8, "zoom": 8},
            enableEvents=["click", "viewState", "layerStatus"],
            style={"flex": 1, "height": "100%"},
        ),
    ],
)

# --- Clientside: high-frequency controls, applied in the browser ------------
app.clientside_callback(
    """(visible) => {
        const p = dash_deckgl_map.ops.patch();
        for (const id of IDS) p.update(id, {visible: visible.includes(id)});
        return p.build();
    }""".replace("IDS", json.dumps(list(LABELS))),
    Output("map", "layers", allow_duplicate=True),
    Input("visible", "value"),
    prevent_initial_call=True,
)
app.clientside_callback(
    "(v) => dash_deckgl_map.ops.update('true-color', {opacity: v})",
    Output("map", "layers", allow_duplicate=True),
    Input("opacity", "value"),
    prevent_initial_call=True,
)
app.clientside_callback(
    """(max, cmap) => dash_deckgl_map.ops.update('nir',
        {style: {rescale: [0, max], colormap: cmap}})""",
    Output("map", "layers", allow_duplicate=True),
    Input("rescale", "value"),
    Input("colormap", "value"),
    prevent_initial_call=True,
)


# --- Server: small Patches ----------------------------------------------------
@callback(Output("legend", "style"), Input("colormap", "value"), State("legend", "style"))
def legend(cmap, style):
    gradient = ", ".join(colormap_stops(cmap, 8))
    return {**style, "background": f"linear-gradient(to right, {gradient})"}


@callback(Output("map", "layerOrder"), Input("reorder", "n_clicks"), prevent_initial_call=True)
def reorder(n):
    rasters = ["true-color", "false-color", "nir"]
    return layer_ops.reorder(["rivers", *rasters] if n % 2 else [*rasters, "rivers"])


@callback(
    Output("map", "layers", allow_duplicate=True),
    Input("points", "n_clicks"),
    prevent_initial_call=True,
)
def add_points(n):
    # Stand-in for an analysis result computed in Python. The data goes to
    # the DataServer; the callback response carries only a URL.
    rng = random.Random(n)
    w, s, e, nth = SCENE_BOUNDS
    points = {
        "lon": [rng.uniform(w, e) for _ in range(2000)],
        "lat": [rng.uniform(s, nth) for _ in range(2000)],
        "score": [round(rng.random(), 3) for _ in range(2000)],
    }
    url = data_server.register("points", points)
    return layer_ops.add(
        ScatterLayer(id="points", url=url, fill_color=[255, 80, 0, 200], radius_pixels=4)
    )


@callback(
    Output("map", "layers", allow_duplicate=True),
    Input("remove-points", "n_clicks"),
    prevent_initial_call=True,
)
def remove_points(_):
    return layer_ops.remove("points")


@callback(Output("map", "fitBounds"), Input("fit", "n_clicks"), prevent_initial_call=True)
def fit(_):
    return SCENE_BOUNDS


@callback(Output("click", "children"), Input("map", "clickInfo"))
def show_click(info):
    return json.dumps(info, indent=1) if info else "Click the map"


@callback(Output("camera", "children"), Input("map", "viewState"))
def show_camera(vs):
    return json.dumps(vs) if vs else ""


@callback(Output("status", "children"), Input("map", "layerStatus"))
def show_status(status):
    return "\n".join(f"{k}: {v.get('state')}" for k, v in (status or {}).items())


if __name__ == "__main__":
    app.run(debug=True)
