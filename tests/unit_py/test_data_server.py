import dash
import pytest

from dash_deckgl_map import COLORMAPS, DataServer, colormap_stops


@pytest.fixture
def server():
    app = dash.Dash(__name__)
    app.layout = dash.html.Div()  # Dash refuses requests without a layout
    return app, DataServer(app)


def test_register_and_fetch(server):
    app, ds = server
    url = ds.register("result", {"type": "FeatureCollection", "features": []})
    assert url.startswith("/_deckmap-data/result?v=")
    client = app.server.test_client()
    resp = client.get(url)
    assert resp.status_code == 200
    assert resp.json == {"type": "FeatureCollection", "features": []}
    assert "max-age" in resp.headers["Cache-Control"]
    assert client.get(url, headers={"If-None-Match": resp.headers["ETag"]}).status_code == 304


def test_new_data_new_url_same_data_same_url(server):
    _, ds = server
    a = ds.register("k", {"x": 1})
    assert ds.register("k", {"x": 1}) == a
    assert ds.register("k", {"x": 2}) != a


def test_geo_interface_and_unregister(server):
    app, ds = server

    class Geo:
        __geo_interface__ = {"type": "Point", "coordinates": [1, 2]}

    url = ds.register("pt", Geo())
    client = app.server.test_client()
    assert client.get(url).json == {"type": "Point", "coordinates": [1, 2]}
    ds.unregister("pt")
    assert client.get(url).status_code == 404


def test_respects_requests_pathname_prefix():
    app = dash.Dash(__name__, requests_pathname_prefix="/apps/x/", routes_pathname_prefix="/")
    assert DataServer(app).register("k", {}).startswith("/apps/x/_deckmap-data/k?v=")


def test_invalid_key(server):
    with pytest.raises(ValueError):
        server[1].register("a/b", {})


def test_colormaps():
    assert "viridis" in COLORMAPS and len(COLORMAPS) > 100
    stops = colormap_stops("viridis", 3)
    assert len(stops) == 3 and all(s.startswith("#") and len(s) == 7 for s in stops)
    assert colormap_stops("viridis", 2, reversed=True) == colormap_stops("viridis", 2)[::-1]
    with pytest.raises(ValueError):
        colormap_stops("nope")
