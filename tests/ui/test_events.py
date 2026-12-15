"""Events: opt-in, rate-limited, and the camera round-trip."""

import json

from dash import Input, Output, html

from dash_deckgl_map import GeoJsonLayer

from .helpers import FIXTURE_BOUNDS, map_app

POLYS = "/fixtures/vector/polygons.geojson"


def events_app(make_app, events, **kwargs):
    app = map_app(
        make_app,
        [GeoJsonLayer(id="polys", url=POLYS)],
        extra=[html.Pre(id="out"), html.Button(id="move"), html.Button(id="fit")],
        events=["layerStatus", *events],
        **kwargs,
    )
    return app


def test_no_events_by_default(make_app, open_map, page, traffic):
    app = map_app(
        make_app, [GeoJsonLayer(id="polys", url=POLYS)], events=[], extra=[html.Pre(id="out")]
    )

    @app.callback(
        Output("out", "children"),
        Input("map", "clickInfo"),
        Input("map", "hoverInfo"),
        Input("map", "viewState"),
        prevent_initial_call=True,
    )
    def show(*args):
        return json.dumps(args)

    m = open_map(app)
    m.wait_idle()
    mark = traffic.mark()
    m.hover_at(10.25, 45.5)
    m.click_at(10.25, 45.5)
    page.mouse.wheel(0, -200)
    page.wait_for_timeout(800)
    assert traffic.callbacks(mark) == []


def test_view_state_is_debounced_and_reported_once(make_app, open_map, page, traffic):
    app = events_app(make_app, ["viewState"], viewStateDebounceMs=200)

    @app.callback(Output("out", "children"), Input("map", "viewState"), prevent_initial_call=True)
    def show(vs):
        return json.dumps(vs)

    m = open_map(app)
    m.wait_idle()
    page.wait_for_timeout(400)
    mark = traffic.mark()
    box = page.locator("#map").bounding_box()
    page.mouse.move(box["x"] + 300, box["y"] + 250)
    page.mouse.down()
    for i in range(15):
        page.mouse.move(box["x"] + 300 - i * 10, box["y"] + 250, steps=2)
    page.mouse.up()
    page.wait_for_function("() => document.querySelector('#out').textContent.length > 0")
    page.wait_for_timeout(500)
    calls = [c for c in traffic.callbacks(mark) if "viewState" in (c.body or "")]
    assert len(calls) == 1, f"a drag must report the camera once, got {len(calls)}"
    vs = json.loads(page.text_content("#out"))
    assert set(vs) == {"longitude", "latitude", "zoom", "pitch", "bearing"}
    assert vs["longitude"] > 10.5, "dragging left moves the camera east"


def test_python_moves_camera_and_echo_does_not_snap(make_app, open_map, page):
    app = events_app(make_app, ["viewState"])

    @app.callback(Output("map", "viewState"), Input("move", "n_clicks"), prevent_initial_call=True)
    def move(_):
        return {"longitude": 12.0, "latitude": 47.0, "zoom": 6}

    m = open_map(app)
    m.wait_idle()
    page.click("#move")
    page.wait_for_function("() => window.__dashDeckMaps.map.viewState().longitude === 12")
    vs = m.view_state()
    assert vs["latitude"] == 47 and vs["zoom"] == 6


def test_fit_bounds_resets_so_it_can_repeat(make_app, open_map, page):
    app = events_app(make_app, [])

    @app.callback(Output("map", "fitBounds"), Input("fit", "n_clicks"), prevent_initial_call=True)
    def fit(_):
        return FIXTURE_BOUNDS

    @app.callback(Output("map", "viewState"), Input("move", "n_clicks"), prevent_initial_call=True)
    def move(_):
        return {"longitude": 0, "latitude": 0, "zoom": 2}

    m = open_map(app)
    m.wait_idle()
    for _ in range(2):
        page.click("#move")
        page.wait_for_function("() => window.__dashDeckMaps.map.viewState().zoom === 2")
        page.click("#fit")
        page.wait_for_function("() => window.__dashDeckMaps.map.viewState().zoom > 7")
        assert abs(m.view_state()["longitude"] - 10.5) < 0.01


def test_hover_is_throttled(make_app, open_map, page, traffic):
    app = events_app(make_app, ["hover"], hoverThrottleMs=300)

    @app.callback(Output("out", "children"), Input("map", "hoverInfo"), prevent_initial_call=True)
    def show(info):
        return json.dumps(info)

    m = open_map(app)
    m.wait_idle()
    mark = traffic.mark()
    box = page.locator("#map").bounding_box()
    # ~1 s of continuous movement over the polygon.
    for i in range(40):
        page.mouse.move(box["x"] + 150 + i, box["y"] + 200 + (i % 3))
        page.wait_for_timeout(25)
    page.wait_for_timeout(500)
    calls = traffic.callbacks(mark)
    assert 1 <= len(calls) <= 6, f"hover must be throttled, got {len(calls)} callbacks"
    info = json.loads(page.text_content("#out"))
    assert info is None or info["layerId"] == "polys"


def test_click_on_empty_map_reports_coordinate(make_app, open_map, page):
    app = events_app(make_app, ["click"])

    @app.callback(Output("out", "children"), Input("map", "clickInfo"), prevent_initial_call=True)
    def show(info):
        return json.dumps(info)

    m = open_map(app)
    m.wait_idle()
    m.click_at(10.5, 45.5)  # between polygons
    page.wait_for_function("() => document.querySelector('#out').textContent.length > 0")
    info = json.loads(page.text_content("#out"))
    assert info["layerId"] is None
    assert abs(info["coordinate"][0] - 10.5) < 0.01
