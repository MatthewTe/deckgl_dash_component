"""Render tests for the raster layer types: multi-cog, mosaic, xyz-raster."""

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
