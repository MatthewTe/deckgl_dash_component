"""Render and pick tests for the vector tile and point types: mvt, scatter."""

import json

from dash import Input, Output, html

from dash_deckgl_map import MvtLayer, ScatterLayer

from .helpers import assert_color, map_app

RED = [255, 0, 0, 255]
POINTS = json.loads(open("tests/fixtures/vector/points.json").read())


def with_click_output(make_app, layer):
    app = map_app(make_app, [layer], extra=[html.Pre(id="click")], events=["layerStatus", "click"])

    @app.callback(Output("click", "children"), Input("map", "clickInfo"))
    def show(info):
        return json.dumps(info)

    return app


def wait_click(page, text):
    page.wait_for_function(
        "t => document.querySelector('#click').textContent.includes(t)", arg=text
    )
    return json.loads(page.text_content("#click"))


def test_mvt_renders_and_picks(make_app, open_map, page):
    layer = MvtLayer(id="tiles", url="/fixtures/mvt/{z}/{x}/{y}.pbf", max_zoom=8, fill_color=RED)
    m = open_map(with_click_output(make_app, layer))
    m.wait_status("tiles")
    m.wait_idle()
    img = m.screenshot()
    assert_color(m.pixel_at(10.25, 45.5, img), (255, 0, 0), where="west polygon")
    assert_color(m.pixel_at(10.5, 45.5, img), (255, 255, 255), where="gap")
    m.click_at(10.75, 45.5)
    info = wait_click(page, "lake")
    assert info["layerId"] == "tiles"
    assert info["properties"]["name"] == "east"
    assert "tile" in info


def test_scatter_inline_columnar(make_app, open_map, page):
    layer = ScatterLayer(id="pts", data=POINTS, fill_color=RED, radius_pixels=8)
    m = open_map(with_click_output(make_app, layer))
    m.wait_status("pts")
    m.wait_idle()
    img = m.screenshot()
    assert_color(m.pixel_at(10.5, 45.5, img), (255, 0, 0), where="center point")
    assert_color(m.pixel_at(10.375, 45.375, img), (255, 255, 255), where="between points")
    m.click_at(10.75, 45.25)
    info = wait_click(page, "p20")
    assert info["properties"] == {"lon": 10.75, "lat": 45.25, "name": "p20"}


def test_scatter_url(make_app, open_map):
    layer = ScatterLayer(id="pts", url="/fixtures/vector/points.json", fill_color=RED)
    m = open_map(map_app(make_app, [layer]))
    m.wait_status("pts")
    m.wait_idle()
    assert_color(m.pixel_at(10.25, 45.75), (255, 0, 0), where="NW point")
