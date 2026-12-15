"""GeoArrow layers (deck.gl-geoarrow): Arrow IPC and GeoParquet by URL, WKB
decoding, column accessors, picking, traffic and error isolation."""

import json

import flask
import pyarrow as pa
import shapely
from dash import Input, Output, dcc, html

from dash_deckgl_map import (
    GeoArrowPathLayer,
    GeoArrowPolygonLayer,
    GeoArrowScatterLayer,
    GeoArrowSolidPolygonLayer,
    layer_ops,
)

from .helpers import assert_color, close, map_app, payload_size

D = "/fixtures/geoarrow/"
WHITE = (255, 255, 255)
RED, GREEN, BLUE = (255, 0, 0), (0, 255, 0), (0, 0, 255)


def layer_prop(page, layer_id: str, prop: str):
    return page.evaluate(
        """([id, prop]) => {
            const l = window.__dashDeckMaps.map.deck().props.layers.find(l => l && l.id === id);
            return l ? JSON.parse(JSON.stringify(l.props[prop] ?? null)) : null;
        }""",
        [layer_id, prop],
    )


# --- rendering -------------------------------------------------------------


def test_scatter_colors_from_column(make_app, open_map):
    layer = GeoArrowScatterLayer(id="pts", url=D + "points.arrow", fill_color="color", radius=12)
    m = open_map(map_app(make_app, [layer]))
    m.wait_status("pts")
    m.wait_idle()
    img = m.screenshot()
    assert_color(m.pixel_at(10.25, 45.5, img), RED, where="west point")
    assert_color(m.pixel_at(10.5, 45.5, img), GREEN, where="middle point")
    assert_color(m.pixel_at(10.75, 45.5, img), BLUE, where="east point")
    assert_color(m.pixel_at(10.5, 45.25, img), WHITE, where="off the points")
    assert m.layer_props("pts")["className"] == "GeoArrowBatchesLayer"


def test_scatter_constant_color_and_radius_column(make_app, open_map):
    layer = GeoArrowScatterLayer(
        id="pts", url=D + "points.arrow", fill_color=[255, 128, 0], radius="radius"
    )
    m = open_map(map_app(make_app, [layer]))
    m.wait_status("pts")
    m.wait_idle()
    img = m.screenshot()
    for lon in (10.25, 10.5, 10.75):
        assert_color(m.pixel_at(lon, 45.5, img), (255, 128, 0), where=f"point at {lon}")
    # radius column: 10, 20, 30 px. 25 px right of each center is only inside the third.
    x, y = m.project(10.75, 45.5)
    assert_color(img.getpixel((round(x + 25), round(y)))[:3], (255, 128, 0), where="r=30 edge")
    x, y = m.project(10.25, 45.5)
    assert_color(img.getpixel((round(x + 25), round(y)))[:3], WHITE, where="outside r=10")


def test_scatter_multi_batch_stream(make_app, open_map):
    layer = GeoArrowScatterLayer(id="pts", url=D + "points_batches.arrow", fill_color="color")
    m = open_map(map_app(make_app, [layer]))
    m.wait_status("pts")
    m.wait_idle()
    img = m.screenshot()
    for lat in (45.25, 45.5, 45.75):
        assert_color(m.pixel_at(10.5, lat, img), (255, 0, 255), where=f"batch point at {lat}")


def test_path_colors_and_multilinestring_gap(make_app, open_map):
    layer = GeoArrowPathLayer(id="lines", url=D + "lines.arrow", color="color", width=8)
    m = open_map(map_app(make_app, [layer]))
    m.wait_status("lines")
    m.wait_idle()
    img = m.screenshot()
    assert_color(m.pixel_at(10.5, 45.25, img), RED, where="south line")
    assert_color(m.pixel_at(10.25, 45.75, img), BLUE, where="north line, west part")
    assert_color(m.pixel_at(10.75, 45.75, img), BLUE, where="north line, east part")
    assert_color(m.pixel_at(10.5, 45.75, img), WHITE, where="gap between parts")
    assert_color(m.pixel_at(10.5, 45.5, img), WHITE, where="between lines")


def assert_polygons(m):
    img = m.screenshot()
    assert_color(m.pixel_at(10.15, 45.5, img), RED, where="west polygon")
    assert_color(m.pixel_at(10.275, 45.5, img), WHITE, where="hole in west polygon")
    assert_color(m.pixel_at(10.72, 45.25, img), BLUE, where="east part 1")
    assert_color(m.pixel_at(10.72, 45.75, img), BLUE, where="east part 2")
    assert_color(m.pixel_at(10.72, 45.5, img), WHITE, where="between east parts")


def test_polygon_holes_and_multipolygon(make_app, open_map):
    layer = GeoArrowPolygonLayer(
        id="polys", url=D + "polygons.arrow", fill_color="color", stroked=False
    )
    m = open_map(map_app(make_app, [layer]))
    m.wait_status("polys")
    m.wait_idle()
    assert_polygons(m)


def test_solid_polygon(make_app, open_map):
    layer = GeoArrowSolidPolygonLayer(id="polys", url=D + "polygons.arrow", fill_color="color")
    m = open_map(map_app(make_app, [layer]))
    m.wait_status("polys")
    m.wait_idle()
    assert_polygons(m)
    assert m.layer_props("polys")["className"] == "GeoArrowBatchesLayer"


def test_polygon_earcut_worker_is_self_hosted(make_app, open_map):
    layer = GeoArrowPolygonLayer(id="polys", url=D + "polygons.arrow", fill_color="color")
    m = open_map(map_app(make_app, [layer]))
    m.wait_status("polys")
    m.wait_idle()
    urls = [r.url for r in m.traffic.requests]
    assert not any("cdn.jsdelivr.net" in u for u in urls), "earcut worker must not come from a CDN"
    assert any("_dash-component-suites/dash_deckgl_map/" in u and "earcut" in u for u in urls)


# --- GeoParquet and WKB ----------------------------------------------------


def test_geoparquet_wkb_and_native_match_arrow(make_app, open_map):
    for url in (D + "polygons_wkb.parquet", D + "polygons_native.parquet", D + "polygons.arrow"):
        layer = GeoArrowSolidPolygonLayer(id="polys", url=url, fill_color="color")
        m = open_map(map_app(make_app, [layer]))
        m.wait_status("polys")
        m.wait_idle()
        assert_polygons(m)


def test_parquet_wasm_loaded_once_and_only_when_needed(make_app, open_map):
    arrow_only = map_app(make_app, [GeoArrowSolidPolygonLayer(id="a", url=D + "polygons.arrow")])
    m = open_map(arrow_only)
    m.wait_status("a")
    m.wait_idle()
    assert not [r for r in m.traffic.requests if "parquet_wasm" in r.url]

    both = map_app(
        make_app,
        [
            GeoArrowSolidPolygonLayer(id="wkb", url=D + "polygons_wkb.parquet"),
            GeoArrowSolidPolygonLayer(id="native", url=D + "polygons_native.parquet"),
        ],
    )
    m = open_map(both)
    m.wait_status("wkb")
    m.wait_status("native")
    wasm = [r for r in m.traffic.requests if "parquet_wasm" in r.url and r.url.endswith(".wasm")]
    assert len(wasm) == 1, [r.url for r in wasm]


def test_postgis_style_route_streams_wkb_arrow(make_app, open_map, page):
    """A Dash-app route answering with Arrow whose geometry is WKB, as from
    `SELECT name, ST_AsBinary(geom) AS geom ...` (no GeoArrow metadata)."""
    app = map_app(make_app, [], extra=[html.Button(id="load")])
    requests = []

    @app.server.route("/api/lines")
    def lines():
        requests.append(dict(flask.request.args))
        rows = [
            ("south", shapely.LineString([(10.1, 45.25), (10.9, 45.25)])),
            ("north", shapely.LineString([(10.1, 45.75), (10.9, 45.75)])),
        ]
        schema = pa.schema([("name", pa.string()), ("geom", pa.binary())])
        sink = pa.BufferOutputStream()
        with pa.ipc.new_stream(sink, schema) as writer:
            for name, geom in rows:  # one batch per row: a streamed response
                writer.write_batch(pa.record_batch([[name], [shapely.to_wkb(geom)]], schema=schema))
        return flask.Response(
            sink.getvalue().to_pybytes(), mimetype="application/vnd.apache.arrow.stream"
        )

    @app.callback(Output("map", "layers"), Input("load", "n_clicks"), prevent_initial_call=True)
    def load(_):
        return layer_ops.add(
            GeoArrowPathLayer(id="db", url="/api/lines?region=test", color=[255, 0, 0], width=8)
        )

    m = open_map(app)
    mark = m.traffic.mark()
    page.click("#load")
    m.wait_status("db")
    m.wait_idle()
    [cb] = m.traffic.callbacks(mark)
    assert payload_size(cb) < 400, "callback response must carry only the URL"
    assert requests == [{"region": "test"}]
    img = m.screenshot()
    assert_color(m.pixel_at(10.5, 45.25, img), RED, where="south line from route")
    assert_color(m.pixel_at(10.5, 45.75, img), RED, where="north line from route")


# --- events, traffic, errors -----------------------------------------------


def test_click_reports_row_properties(make_app, open_map, page):
    layer = GeoArrowScatterLayer(id="pts", url=D + "points.arrow", fill_color="color", radius=15)
    app = map_app(make_app, [layer], extra=[html.Pre(id="click")], events=["click"])

    @app.callback(Output("click", "children"), Input("map", "clickInfo"))
    def show(info):
        return json.dumps(info)

    m = open_map(app)
    m.wait_idle()
    m.click_at(10.25, 45.5)
    page.wait_for_function("() => document.querySelector('#click').textContent.includes('pts')")
    info = json.loads(page.text_content("#click"))
    assert info["layerId"] == "pts"
    props = info["properties"]
    assert props["name"] == "west"
    assert props["id"] == 1, "int64 must arrive as a JSON number"
    assert props["color"] == [255, 0, 0, 255]
    assert "geometry" not in props
    assert info["index"] == 0


def test_style_changes_do_not_refetch(make_app, open_map, page, traffic):
    layer = GeoArrowScatterLayer(id="pts", url=D + "points.arrow", fill_color=[0, 0, 0], radius=12)
    app = map_app(make_app, [layer], extra=[dcc.Input(id="mode", value="")])
    app.clientside_callback(
        """(mode) => {
            const u = {
                opacity: {opacity: 0.99},
                column: {fillColor: 'color'},
                constant: {fillColor: [255, 128, 0, 255], radius: 'radius'},
            }[mode];
            return u ? dash_deckgl_map.ops.update('pts', u) : window.dash_clientside.no_update;
        }""",
        Output("map", "layers"),
        Input("mode", "value"),
        prevent_initial_call=True,
    )
    m = open_map(app)
    m.wait_status("pts")
    m.wait_idle()
    creations = m.source_creations()
    mark = traffic.mark()

    page.fill("#mode", "opacity")
    page.wait_for_function("() => window.__dashDeckMaps.map.layerProps('pts').opacity === 0.99")
    page.fill("#mode", "column")
    page.wait_for_function(
        "() => window.__dashDeckMaps.map.deck().props.layers"
        ".some(l => l && l.id === 'pts' && l.props.accessors.fillColor === 'color')"
    )
    m.wait_idle()
    assert_color(m.pixel_at(10.5, 45.5), GREEN, where="column color applied")
    page.fill("#mode", "constant")
    page.wait_for_function(
        "() => window.__dashDeckMaps.map.deck().props.layers"
        ".some(l => l && l.id === 'pts' && l.props.accessors.radius === 'radius')"
    )
    m.wait_idle()
    assert_color(m.pixel_at(10.5, 45.5), (255, 128, 0), where="constant color applied")

    assert traffic.data(mark, contains="/fixtures/") == [], "style changes must not refetch"
    assert traffic.callbacks(mark) == []
    assert m.source_creations() == creations


def test_errors_fail_only_their_layer(make_app, open_map):
    layers = [
        GeoArrowScatterLayer(id="missing", url=D + "nope.arrow"),
        GeoArrowScatterLayer(id="mismatch", url=D + "polygons.arrow"),
        GeoArrowScatterLayer(id="nocol", url=D + "points.arrow", geometry_column="nope"),
        GeoArrowScatterLayer(id="badaccessor", url=D + "points.arrow", fill_color="nope"),
        GeoArrowScatterLayer(id="compressed", url=D + "points_compressed.arrow"),
        GeoArrowScatterLayer(id="ok", url=D + "points.arrow", fill_color="color", radius=12),
    ]
    m = open_map(map_app(make_app, layers))
    expected = {
        "missing": "404",
        "mismatch": "geometry",
        "nocol": "nope",
        "badaccessor": "nope",
        "compressed": "compress",
    }
    for layer_id, needle in expected.items():
        status = m.wait_status(layer_id, "error")
        assert needle in status["message"].lower(), (layer_id, status)
    m.wait_status("ok")
    m.wait_idle()
    assert_color(m.pixel_at(10.5, 45.5), GREEN, where="healthy layer still renders")
    assert not close(m.pixel_at(10.15, 45.5), RED), "mismatched layer must not draw"
