"""Layer CRUD through server callbacks with `layer_ops` Patches, plus draw
order, and the size of what crosses the network for each operation."""

import json

from dash import Input, Output, html

from dash_deckgl_map import CogLayer, GeoJsonLayer, layer_ops

from .helpers import assert_color, map_app

RGB = "/fixtures/cog/rgb.tif"
POLYS = "/fixtures/vector/polygons.geojson"
RED = [255, 0, 0, 255]

# Generous bound for a Patch touching one field of one layer. A full layers
# dict with these specs is much larger; the point is that one change never
# resends the others.
SMALL_PATCH_BYTES = 400


def crud_app(make_app):
    buttons = [
        html.Button(id=name, children=name)
        for name in ("add", "remove", "restyle", "reorder", "replace")
    ]
    app = map_app(
        make_app,
        [CogLayer(id="rgb", url=RGB)],
        extra=buttons,
    )

    @app.callback(
        Output("map", "layers", allow_duplicate=True),
        Input("add", "n_clicks"),
        prevent_initial_call=True,
    )
    def add(_):
        return layer_ops.add(GeoJsonLayer(id="polys", url=POLYS, fill_color=RED))

    @app.callback(
        Output("map", "layers", allow_duplicate=True),
        Input("remove", "n_clicks"),
        prevent_initial_call=True,
    )
    def remove(_):
        return layer_ops.remove("polys")

    @app.callback(
        Output("map", "layers", allow_duplicate=True),
        Input("restyle", "n_clicks"),
        prevent_initial_call=True,
    )
    def restyle(_):
        return layer_ops.update("polys", fill_color=[0, 0, 255, 255])

    @app.callback(
        Output("map", "layerOrder"), Input("reorder", "n_clicks"), prevent_initial_call=True
    )
    def reorder(_):
        return layer_ops.reorder(["polys", "rgb"])

    @app.callback(
        Output("map", "layers", allow_duplicate=True),
        Input("replace", "n_clicks"),
        prevent_initial_call=True,
    )
    def replace(_):
        p = layer_ops.remove("rgb")
        return layer_ops.add(CogLayer(id="rgb2", url=RGB, opacity=0.5), patch=p)

    return app


def last_callback_size(traffic, mark):
    calls = traffic.callbacks(mark)
    assert len(calls) == 1, f"expected one callback, got {len(calls)}"
    return len(calls[0].response_body or b"")


def test_add_update_remove_reorder(make_app, open_map, page, traffic):
    m = open_map(crud_app(make_app))
    m.wait_status("rgb")
    m.wait_idle()
    rgb_fetches = len(traffic.data(contains="rgb.tif"))

    # add: drawn on top without touching layerOrder
    mark = traffic.mark()
    page.click("#add")
    m.wait_layers(["rgb", "polys"])
    m.wait_status("polys")
    m.wait_idle()
    assert_color(m.pixel_at(10.25, 45.5), (255, 0, 0), where="polygon on top")

    # update one field: tiny response, polygon data not refetched
    page.wait_for_timeout(100)
    mark = traffic.mark()
    page.click("#restyle")
    page.wait_for_function(
        "() => JSON.stringify(window.__dashDeckMaps.map.deck().props.layers"
        ".find(l => l.id === 'polys').props.getFillColor) === '[0,0,255,255]'"
    )
    m.wait_idle()
    assert last_callback_size(traffic, mark) < SMALL_PATCH_BYTES
    assert traffic.data(mark) == []
    assert_color(m.pixel_at(10.25, 45.5), (0, 0, 255), where="restyled polygon")

    # reorder: raster on top now covers the polygon
    page.click("#reorder")
    m.wait_layers(["polys", "rgb"])
    m.wait_idle()
    assert_color(m.pixel_at(10.25, 45.75), (255, 0, 0), where="raster NW over polygon")

    # remove: other layers and their data untouched
    mark = traffic.mark()
    page.click("#remove")
    m.wait_layers(["rgb"])
    assert last_callback_size(traffic, mark) < SMALL_PATCH_BYTES
    assert "polys" not in m.status()
    assert len(traffic.data(contains="rgb.tif")) == rgb_fetches, "rgb must not reload"


def test_remove_and_add_in_one_patch(make_app, open_map, page):
    m = open_map(crud_app(make_app))
    m.wait_status("rgb")
    page.click("#replace")
    m.wait_layers(["rgb2"])
    m.wait_status("rgb2")
    assert m.layer_props("rgb2")["opacity"] == 0.5


def test_patch_payload_is_by_id(make_app, open_map, page, traffic):
    m = open_map(crud_app(make_app))
    m.wait_status("rgb")
    page.click("#add")
    m.wait_status("polys")
    mark = traffic.mark()
    page.click("#restyle")
    page.wait_for_function(
        "() => JSON.stringify(window.__dashDeckMaps.map.deck().props.layers"
        ".find(l => l.id === 'polys').props.getFillColor) === '[0,0,255,255]'"
    )
    body = json.loads(traffic.callbacks(mark)[0].response_body)
    ops = body["response"]["map"]["layers"]["operations"]
    assert ops == [
        {
            "operation": "Assign",
            "location": ["polys", "fillColor"],
            "params": {"value": [0, 0, 255, 255]},
        }
    ]
