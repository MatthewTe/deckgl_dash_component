"""`DataServer`: data computed in a callback reaches the map by URL, not in the response."""

from dash import Input, Output, html

from dash_deckgl_map import DataServer, GeoJsonLayer, layer_ops

from .helpers import assert_color, map_app, payload_size

RED = [255, 0, 0, 255]
BLUE = [0, 0, 255, 255]


def square(w, s, e, n, name):
    return {
        "type": "Feature",
        "properties": {"name": name},
        "geometry": {"type": "Polygon", "coordinates": [[[w, s], [e, s], [e, n], [w, n], [w, s]]]},
    }


def fc(*features):
    return {"type": "FeatureCollection", "features": list(features)}


def test_callback_data_served_by_url(make_app, open_map, page):
    app = map_app(make_app, [], extra=[html.Button(id="run"), html.Button(id="again")])
    data_server = DataServer(app)
    # Big enough that sending it inline would clearly show up in the response size.
    padding = "x" * 20_000

    @app.callback(Output("map", "layers"), Input("run", "n_clicks"), prevent_initial_call=True)
    def run(_):
        data = fc(square(10.1, 45.1, 10.9, 45.9, padding))
        url = data_server.register("result", data)
        return layer_ops.add(GeoJsonLayer(id="result", url=url, fill_color=RED))

    @app.callback(
        Output("map", "layers", allow_duplicate=True),
        Input("again", "n_clicks"),
        prevent_initial_call=True,
    )
    def again(_):
        # New data under the same key: new URL, so the layer reloads.
        data = fc(square(10.1, 45.1, 10.9, 45.9, "second"))
        url = data_server.register("result", data)
        return layer_ops.add(GeoJsonLayer(id="result", url=url, fill_color=BLUE))

    m = open_map(app)
    mark = m.traffic.mark()
    page.click("#run")
    m.wait_status("result")
    m.wait_idle()

    [cb] = m.traffic.callbacks(mark)
    assert payload_size(cb) < 500, "callback response must carry a URL, not the data"
    fetched = m.traffic.data(mark, contains="/_deckmap-data/result")
    assert len(fetched) == 1
    assert "?v=" in fetched[0].url
    assert_color(m.pixel_at(10.5, 45.5), (255, 0, 0), where="served polygon")

    mark = m.traffic.mark()
    with page.expect_response(lambda r: "/_deckmap-data/result" in r.url):
        page.click("#again")
    m.wait_status("result")
    m.wait_idle()
    refetched = m.traffic.data(mark, contains="/_deckmap-data/result")
    assert len(refetched) == 1 and refetched[0].url != fetched[0].url
    assert_color(m.pixel_at(10.5, 45.5), (0, 0, 255), where="re-registered polygon")
