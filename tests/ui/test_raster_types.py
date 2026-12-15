"""Render tests for the raster layer types: multi-cog, mosaic, xyz-raster."""

from dash import Input, Output, dcc

from dash_deckgl_map import MosaicLayer, MultiCogLayer, RasterStyle, XyzRasterLayer

from .helpers import assert_color, close, map_app

BANDS = {
    "red": "/fixtures/cog/band_red.tif",
    "green": "/fixtures/cog/band_green.tif",
    "blue": "/fixtures/cog/band_blue.tif",
}


def test_multi_cog_composite(make_app, open_map):
    layer = MultiCogLayer(
        id="scene",
        urls=BANDS,
        composite={"r": "red", "g": "green", "b": "blue"},
        style=RasterStyle(rescale=(0, 10000)),
    )
    m = open_map(map_app(make_app, [layer]))
    m.wait_status("scene")
    m.wait_idle()
    img = m.screenshot()
    # red: west half, green: north half.
    assert_color(m.pixel_at(10.25, 45.75, img), (255, 255, 0), where="NW (red+green)")
    assert_color(m.pixel_at(10.75, 45.75, img), (0, 255, 0), where="NE (green)")
    assert_color(m.pixel_at(10.25, 45.25, img), (255, 0, 0), where="SW (red)")
    assert_color(m.pixel_at(10.75, 45.25, img), (0, 0, 0), where="SE (none)")
    assert m.layer_props("scene")["className"] == "MultiCOGLayer"


def test_multi_cog_rescale_in_data_units(make_app, open_map):
    # 10000 / 20000 -> half brightness: uint16 normalization is undone.
    layer = MultiCogLayer(
        id="scene",
        urls=BANDS,
        composite={"r": "red", "g": "green", "b": "blue"},
        style=RasterStyle(rescale=(0, 20000)),
    )
    m = open_map(map_app(make_app, [layer]))
    m.wait_status("scene")
    m.wait_idle()
    assert_color(m.pixel_at(10.25, 45.25), (128, 0, 0), where="SW at half range")


def test_mosaic_items(make_app, open_map):
    layer = MosaicLayer(
        id="mosaic",
        items=[
            {"url": "/fixtures/cog/mosaic_west.tif", "bbox": [10.0, 45.0, 10.5, 46.0]},
            {"url": "/fixtures/cog/mosaic_east.tif", "bbox": [10.5, 45.0, 11.0, 46.0]},
        ],
    )
    m = open_map(map_app(make_app, [layer]))
    m.wait_status("mosaic")
    m.wait_idle()
    img = m.screenshot()
    assert_color(m.pixel_at(10.25, 45.5, img), (255, 0, 0), where="west item")
    assert_color(m.pixel_at(10.75, 45.5, img), (0, 0, 255), where="east item")


def test_xyz_raster_tiles(make_app, open_map):
    layer = XyzRasterLayer(id="xyz", url="/tiles/xyz/{z}/{x}/{y}.png")
    m = open_map(map_app(make_app, [layer]))
    m.wait_status("xyz")
    m.wait_idle()
    rgb = m.pixel_at(10.5, 45.5)
    assert close(rgb, (255, 0, 255)) or close(rgb, (0, 255, 255)), rgb
    assert any("/tiles/xyz/" in r.url for r in m.traffic.requests)


STAC = "/fixtures/stac/page1.json"
VRT = "/fixtures/vrt/mosaic.vrt"


def assert_west_red_east_blue(m):
    img = m.screenshot()
    assert_color(m.pixel_at(10.25, 45.5, img), (255, 0, 0), where="west item")
    assert_color(m.pixel_at(10.75, 45.5, img), (0, 0, 255), where="east item")


def test_mosaic_stac_url_follows_pages(make_app, open_map):
    m = open_map(map_app(make_app, [MosaicLayer(id="mosaic", stac_url=STAC)]))
    m.wait_status("mosaic")
    m.wait_idle()
    assert_west_red_east_blue(m)
    pages = [r.url for r in m.traffic.data(contains="/fixtures/stac/")]
    assert [p.rsplit("/", 1)[1] for p in pages] == ["page1.json", "page2.json"]
    # The item without the "visual" asset (a second copy of mosaic_west) is
    # skipped, so only the two real items are opened.
    assert m.traffic.data(contains="/fixtures/cog/mosaic_")


def test_mosaic_vrt_url(make_app, open_map):
    m = open_map(map_app(make_app, [MosaicLayer(id="mosaic", vrt_url=VRT)]))
    m.wait_status("mosaic")
    m.wait_idle()
    assert_west_red_east_blue(m)
    assert len(m.traffic.data(contains="/fixtures/vrt/")) == 1


def test_mosaic_extent_limits_loading(make_app, open_map):
    layer = MosaicLayer(id="mosaic", stac_url=STAC, extent=(10.0, 45.0, 10.4, 46.0))
    m = open_map(map_app(make_app, [layer]))
    m.wait_status("mosaic")
    m.wait_idle()
    img = m.screenshot()
    assert_color(m.pixel_at(10.25, 45.5, img), (255, 0, 0), where="west item (in extent)")
    assert not close(m.pixel_at(10.75, 45.5, img), (0, 0, 255)), "east item must not draw"
    assert m.traffic.data(contains="mosaic_east.tif") == [], "east item must not be fetched"


def test_mosaic_update_does_not_refetch_items(make_app, open_map, page, traffic):
    layer = MosaicLayer(id="mosaic", stac_url=STAC, style=RasterStyle(rescale=(0, 255)))
    app = map_app(make_app, [layer], extra=[dcc.Input(id="max", type="number", value=255)])
    app.clientside_callback(
        "(v) => dash_deckgl_map.ops.update('mosaic', {opacity: 0.99, style: {rescale: [0, v]}})",
        Output("map", "layers"),
        Input("max", "value"),
        prevent_initial_call=True,
    )
    m = open_map(app)
    m.wait_status("mosaic")
    m.wait_idle()
    creations = m.source_creations()
    mark = traffic.mark()
    page.fill("#max", "510")
    page.wait_for_function("() => window.__dashDeckMaps.map.layerProps('mosaic').opacity === 0.99")
    m.wait_idle()
    # Styled single band (band 1) is gray; half range halves its brightness.
    assert_color(m.pixel_at(10.25, 45.5), (128, 128, 128), where="west item at half range")
    assert traffic.data(mark, contains="/fixtures/") == [], "no STAC pages or tiles refetched"
    assert traffic.callbacks(mark) == []
    assert m.source_creations() == creations


def test_mosaic_bad_stac_url_fails_only_that_layer(make_app, open_map):
    layers = [
        MosaicLayer(id="broken", stac_url="/fixtures/stac/missing.json"),
        MosaicLayer(id="vrt", vrt_url=VRT),
    ]
    m = open_map(map_app(make_app, layers))
    status = m.wait_status("broken", "error")
    assert "404" in status["message"]
    m.wait_status("vrt")
    m.wait_idle()
    assert_west_red_east_blue(m)


def test_mosaic_zoom_to_source(make_app, open_map):
    layer = MosaicLayer(id="mosaic", vrt_url=VRT, zoom_to_source=True)
    app = map_app(
        make_app,
        [layer],
        fitBounds=None,
        initialViewState={"longitude": -60, "latitude": -20, "zoom": 2},
    )
    m = open_map(app)
    m.wait_status("mosaic")
    m.wait_idle()
    vs = m.view_state()
    assert abs(vs["longitude"] - 10.5) < 0.05 and abs(vs["latitude"] - 45.5) < 0.05, vs
    assert vs["zoom"] > 6, vs
