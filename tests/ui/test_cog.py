"""`cog` layer: renders, reports status, and never reloads on style changes."""

from dash import Input, Output, dcc, html

from dash_deckgl_map import CogLayer, DeckMap, layer_ops

from .helpers import FIXTURE_BOUNDS, MAP_STYLE, assert_color

RGB_URL = "/fixtures/cog/rgb.tif"


def cog_app(make_app, **layer_kwargs):
    app = make_app()
    app.layout = html.Div(
        [
            DeckMap(
                id="map",
                layers=layer_ops.to_dict([CogLayer(id="rgb", url=RGB_URL, **layer_kwargs)]),
                fitBounds=FIXTURE_BOUNDS,
                fitBoundsOptions={"padding": 0},
                enableEvents=["layerStatus"],
                style=MAP_STYLE,
            ),
            dcc.Slider(id="opacity", min=0, max=1, value=1),
            html.Pre(id="status"),
        ]
    )

    @app.callback(Output("map", "layers"), Input("opacity", "value"), prevent_initial_call=True)
    def set_opacity(value):
        return layer_ops.update("rgb", opacity=value)

    @app.callback(Output("status", "children"), Input("map", "layerStatus"))
    def show_status(status):
        return repr(status)

    return app


def test_cog_renders_quadrants(make_app, open_map):
    m = open_map(cog_app(make_app))
    m.wait_status("rgb")
    m.wait_idle()
    img = m.screenshot()
    assert_color(m.pixel_at(10.25, 45.75, img), (255, 0, 0), where="NW")
    assert_color(m.pixel_at(10.75, 45.75, img), (0, 255, 0), where="NE")
    assert_color(m.pixel_at(10.25, 45.25, img), (0, 0, 255), where="SW")
    assert_color(m.pixel_at(10.75, 45.25, img), (255, 255, 255), where="SE")
    assert m.layer_ids() == ["rgb"]
    assert m.layer_props("rgb")["className"] == "COGLayer"
    assert not m.page_errors


def test_cog_status_reaches_dash(make_app, open_map, page):
    m = open_map(cog_app(make_app))
    m.wait_status("rgb")
    page.wait_for_function(
        "() => document.querySelector('#status').textContent.includes(\"'ready'\")"
    )


def test_cog_opacity_change_does_not_reload(make_app, open_map, page, traffic):
    m = open_map(cog_app(make_app))
    m.wait_status("rgb")
    m.wait_idle()
    creations = m.source_creations()
    mark = traffic.mark()
    page.evaluate("""() => window.dash_clientside.set_props('opacity', {value: 0.3})""")
    page.wait_for_function("() => window.__dashDeckMaps.map.layerProps('rgb').opacity === 0.3")
    m.wait_idle()
    assert traffic.data(mark) == [], "opacity change must not refetch COG data"
    assert m.source_creations() == creations


def test_bad_url_fails_only_that_layer(make_app, open_map):
    app = make_app()
    app.layout = DeckMap(
        id="map",
        layers=layer_ops.to_dict(
            [
                CogLayer(id="broken", url="/fixtures/cog/missing.tif"),
                CogLayer(id="rgb", url=RGB_URL),
            ]
        ),
        fitBounds=FIXTURE_BOUNDS,
        style=MAP_STYLE,
    )
    m = open_map(app)
    status = m.wait_status("broken", "error")
    assert status["message"]
    m.wait_status("rgb")
    m.wait_idle()
    assert_color(m.pixel_at(10.25, 45.75), (255, 0, 0), where="NW of healthy layer")
