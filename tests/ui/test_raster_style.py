"""Raster `style`: rescale, colormap, band selection, nodata, and in-place
updates that never refetch tiles."""

from dash import Input, Output, dcc

from dash_deckgl_map import CogLayer, RasterStyle, colormap_stops

from .helpers import assert_color, map_app

DEM = "/fixtures/cog/dem.tif"  # float32: west 500, east 2500, nodata square


def hex_rgb(h):
    return tuple(int(h[i : i + 2], 16) for i in (1, 3, 5))


def test_float_rescale_gray(make_app, open_map):
    layer = CogLayer(id="dem", url=DEM, style=RasterStyle(rescale=(0, 3000)))
    m = open_map(map_app(make_app, [layer]))
    m.wait_status("dem")
    m.wait_idle()
    img = m.screenshot()
    assert_color(m.pixel_at(10.1, 45.5, img), (42, 42, 42), tol=6, where="west 500/3000")
    assert_color(m.pixel_at(10.9, 45.5, img), (212, 212, 212), tol=6, where="east 2500/3000")
    # The file's nodata square in the middle is transparent (page is white).
    assert_color(m.pixel_at(10.5, 45.5, img), (255, 255, 255), tol=6, where="nodata")


def test_colormap_matches_python_stops(make_app, open_map):
    layer = CogLayer(id="dem", url=DEM, style=RasterStyle(rescale=(500, 2500), colormap="viridis"))
    m = open_map(map_app(make_app, [layer]))
    m.wait_status("dem")
    m.wait_idle()
    img = m.screenshot()
    low, *_, high = colormap_stops("viridis", 2)
    assert_color(m.pixel_at(10.1, 45.5, img), hex_rgb(low), tol=12, where="min -> first stop")
    assert_color(m.pixel_at(10.9, 45.5, img), hex_rgb(high), tol=12, where="max -> last stop")


def test_band_selection(make_app, open_map):
    # Band 2 (green) of the RGB fixture as gray: NE (green) bright, NW (red) dark.
    layer = CogLayer(id="g", url="/fixtures/cog/rgb.tif", style=RasterStyle(band=2))
    m = open_map(map_app(make_app, [layer]))
    m.wait_status("g")
    m.wait_idle()
    img = m.screenshot()
    assert_color(m.pixel_at(10.75, 45.75, img), (255, 255, 255), where="NE green band")
    assert_color(m.pixel_at(10.25, 45.75, img), (0, 0, 0), where="NW green band")


def test_style_nodata_override(make_app, open_map):
    layer = CogLayer(id="dem", url=DEM, style=RasterStyle(rescale=(0, 3000), nodata=500))
    m = open_map(map_app(make_app, [layer]))
    m.wait_status("dem")
    m.wait_idle()
    assert_color(m.pixel_at(10.1, 45.5), (255, 255, 255), tol=6, where="500 is now nodata")


def test_style_change_redraws_without_fetching(make_app, open_map, page, traffic):
    layer = CogLayer(id="dem", url=DEM, style=RasterStyle(rescale=(0, 3000)))
    app = map_app(make_app, [layer], extra=[dcc.Input(id="max", type="number", value=3000)])
    app.clientside_callback(
        "(v) => dash_deckgl_map.ops.update('dem', {style: {rescale: [0, v], colormap: 'magma'}})",
        Output("map", "layers"),
        Input("max", "value"),
        prevent_initial_call=True,
    )
    m = open_map(app)
    m.wait_status("dem")
    m.wait_idle()
    before = m.pixel_at(10.9, 45.5)
    creations = m.source_creations()
    mark = traffic.mark()
    page.fill("#max", "2500")
    page.wait_for_function(
        "() => window.__dashDeckMaps.map.deck().props.layers.some("
        "l => l.id === 'dem' && JSON.stringify(l.props.updateTriggers).includes('magma'))"
    )
    m.wait_idle()
    after = m.pixel_at(10.9, 45.5)
    assert after != before, "style change must be visible"
    assert traffic.data(mark) == [], "style change must not fetch tiles"
    assert traffic.callbacks(mark) == [], "clientside update must not call the server"
    assert m.source_creations() == creations
