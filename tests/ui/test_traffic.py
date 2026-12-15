"""Network-traffic regression tests: the component's core promise.

- A style change through a server callback sends a small Patch and fetches
  no data.
- The same change through a clientside callback causes no server request at
  all.
- Showing/hiding a layer keeps its data loaded.
"""

from dash import Input, Output, dcc

from dash_deckgl_map import CogLayer, GeoJsonLayer, layer_ops

from .helpers import map_app

RGB = "/fixtures/cog/rgb.tif"
POLYS = "/fixtures/vector/polygons.geojson"


def layers():
    return [
        CogLayer(id="rgb", url=RGB),
        GeoJsonLayer(id="polys", url=POLYS),
    ]


def test_server_opacity_patch_is_small(make_app, open_map, page, traffic):
    app = map_app(make_app, layers(), extra=[dcc.Input(id="op", type="number", value=1)])

    @app.callback(Output("map", "layers"), Input("op", "value"), prevent_initial_call=True)
    def set_opacity(v):
        return layer_ops.update("rgb", opacity=v)

    m = open_map(app)
    m.wait_status("rgb")
    m.wait_status("polys")
    m.wait_idle()
    creations = m.source_creations()
    mark = traffic.mark()
    page.fill("#op", "0.4")
    page.wait_for_function("() => window.__dashDeckMaps.map.layerProps('rgb').opacity === 0.4")
    m.wait_idle()
    calls = traffic.callbacks(mark)
    assert len(calls) == 1
    assert len(calls[0].response_body) < 300, calls[0].response_body
    assert traffic.data(mark) == []
    assert m.source_creations() == creations


def test_clientside_slider_makes_no_requests(make_app, open_map, page, traffic):
    app = map_app(make_app, layers(), extra=[dcc.Input(id="op", type="number", value=1)])
    app.clientside_callback(
        "(v) => dash_deckgl_map.ops.update('rgb', {opacity: v})",
        Output("map", "layers"),
        Input("op", "value"),
        prevent_initial_call=True,
    )
    m = open_map(app)
    m.wait_status("rgb")
    m.wait_idle()
    mark = traffic.mark()
    for v in ("0.9", "0.7", "0.5", "0.3"):
        page.fill("#op", v)
    page.wait_for_function("() => window.__dashDeckMaps.map.layerProps('rgb').opacity === 0.3")
    m.wait_idle()
    assert traffic.since(mark) == [], [r.url for r in traffic.since(mark)]


def test_hide_and_show_keeps_data(make_app, open_map, page, traffic):
    app = map_app(
        make_app, layers(), extra=[dcc.Checklist(id="vis", options=["rgb"], value=["rgb"])]
    )
    app.clientside_callback(
        "(v) => dash_deckgl_map.ops.update('rgb', {visible: v.includes('rgb')})",
        Output("map", "layers"),
        Input("vis", "value"),
        prevent_initial_call=True,
    )
    m = open_map(app)
    m.wait_status("rgb")
    m.wait_idle()
    creations = m.source_creations()
    mark = traffic.mark()
    page.click("input[type=checkbox]")
    page.wait_for_function("() => window.__dashDeckMaps.map.layerProps('rgb').visible === false")
    page.click("input[type=checkbox]")
    page.wait_for_function("() => window.__dashDeckMaps.map.layerProps('rgb').visible === true")
    m.wait_idle()
    assert traffic.data(mark) == []
    assert m.source_creations() == creations
