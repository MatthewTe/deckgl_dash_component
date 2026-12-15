"""`geojson` layer: URL and inline data, styling, and click payloads."""

import json

from dash import Input, Output, html

from dash_deckgl_map import DeckMap, GeoJsonLayer, layer_ops

from .helpers import FIXTURE_BOUNDS, MAP_STYLE, assert_color

URL = "/fixtures/vector/polygons.geojson"
RED = [255, 0, 0, 255]


def geojson_app(make_app, layer):
    app = make_app()
    app.layout = html.Div(
        [
            DeckMap(
                id="map",
                layers=layer_ops.to_dict([layer]),
                fitBounds=FIXTURE_BOUNDS,
                fitBoundsOptions={"padding": 0},
                enableEvents=["click"],
                style=MAP_STYLE,
            ),
            html.Pre(id="click"),
        ]
    )

    @app.callback(Output("click", "children"), Input("map", "clickInfo"))
    def show_click(info):
        return json.dumps(info)

    return app


def test_geojson_url_renders(make_app, open_map):
    layer = GeoJsonLayer(id="polys", url=URL, fill_color=RED, auto_highlight=False)
    m = open_map(geojson_app(make_app, layer))
    m.wait_status("polys")
    m.wait_idle()
    img = m.screenshot()
    assert_color(m.pixel_at(10.25, 45.5, img), (255, 0, 0), where="inside west polygon")
    # Between the polygons: empty map (white page background).
    assert_color(m.pixel_at(10.5, 45.5, img), (255, 255, 255), where="gap")


def test_geojson_inline_ready_immediately(make_app, open_map):
    fc = json.loads(open("tests/fixtures/vector/polygons.geojson").read())
    layer = GeoJsonLayer(id="polys", data=fc, fill_color=RED)
    m = open_map(geojson_app(make_app, layer))
    m.wait_status("polys")
    assert m.traffic.data(contains="polygons.geojson") == []


def test_geojson_click_reports_properties(make_app, open_map, page):
    layer = GeoJsonLayer(id="polys", url=URL, fill_color=RED)
    m = open_map(geojson_app(make_app, layer))
    m.wait_status("polys")
    m.wait_idle()
    m.click_at(10.75, 45.5)
    page.wait_for_function("() => document.querySelector('#click').textContent.includes('lake')")
    info = json.loads(page.text_content("#click"))
    assert info["layerId"] == "polys"
    assert info["properties"] == {"name": "east", "kind": "lake"}
    assert info["featureId"] == 2
    assert abs(info["coordinate"][0] - 10.75) < 0.01
