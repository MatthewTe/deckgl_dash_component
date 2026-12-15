"""Screenshot regression tests: one scene per layer type vs committed PNGs.

Software WebGL, fonts and antialiasing differ between machines, so the
baselines are only valid in the pinned Playwright Docker image. These tests
are skipped unless DECKMAP_SCREENSHOTS=1, which `make test-ui-docker` (and CI)
sets. The functional pixel checks in the other test files run everywhere.

Update baselines after an intended visual change:

    make update-baselines
"""

from __future__ import annotations

import io
import os
from pathlib import Path

import pytest
from PIL import Image
from pixelmatch.contrib.PIL import pixelmatch

from dash_deckgl_map import (
    CogLayer,
    GeoArrowPathLayer,
    GeoArrowPolygonLayer,
    GeoArrowScatterLayer,
    GeoArrowSolidPolygonLayer,
    GeoJsonLayer,
    MosaicLayer,
    MultiCogLayer,
    MvtLayer,
    RasterStyle,
    ScatterLayer,
    XyzRasterLayer,
)

from .conftest import IN_DOCKER_IMAGE
from .helpers import map_app

BASELINES = Path(__file__).parent / "baselines"
UPDATE = os.environ.get("DECKMAP_UPDATE_BASELINES") == "1"
# Fraction of pixels allowed to differ (beyond pixelmatch's per-pixel
# threshold); absorbs edge antialiasing, catches any real change.
MAX_DIFF_RATIO = 0.002

pytestmark = [
    pytest.mark.screenshot,
    pytest.mark.skipif(
        not IN_DOCKER_IMAGE, reason="screenshot baselines only valid in the Playwright image"
    ),
]

BASEMAP = {"basemap": "/tiles/basemap/{z}/{x}/{y}.png", "basemapAttribution": "Test tiles"}
POINTS = {"lon": [10.25, 10.5, 10.75], "lat": [45.25, 45.5, 45.75], "name": ["a", "b", "c"]}

GA = "/fixtures/geoarrow/"
SCENES = {
    "cog_rgb": [CogLayer(id="l", url="/fixtures/cog/rgb.tif")],
    "cog_styled": [
        CogLayer(
            id="l",
            url="/fixtures/cog/dem.tif",
            style=RasterStyle(rescale=(0, 3000), colormap="viridis"),
        )
    ],
    "multi_cog": [
        MultiCogLayer(
            id="l",
            urls={
                "r": "/fixtures/cog/band_red.tif",
                "g": "/fixtures/cog/band_green.tif",
                "b": "/fixtures/cog/band_blue.tif",
            },
            composite={"r": "r", "g": "g", "b": "b"},
            style=RasterStyle(rescale=(0, 10000)),
        )
    ],
    "mosaic": [
        MosaicLayer(
            id="l",
            items=[
                {"url": "/fixtures/cog/mosaic_west.tif", "bbox": [10.0, 45.0, 10.5, 46.0]},
                {"url": "/fixtures/cog/mosaic_east.tif", "bbox": [10.5, 45.0, 11.0, 46.0]},
            ],
        )
    ],
    # STAC by URL, styled, with an extent (items overlapping it draw in full).
    "mosaic_stac": [
        MosaicLayer(
            id="l",
            stac_url="/fixtures/stac/page1.json",
            style=RasterStyle(rescale=(0, 255), colormap="viridis"),
            extent=(10.0, 45.0, 10.75, 46.0),
        )
    ],
    "geojson": [GeoJsonLayer(id="l", url="/fixtures/vector/polygons.geojson")],
    "mvt": [MvtLayer(id="l", url="/fixtures/mvt/{z}/{x}/{y}.pbf", max_zoom=8)],
    "scatter": [ScatterLayer(id="l", data=POINTS, radius_pixels=10, stroked=True)],
    "geoarrow_scatter": [
        GeoArrowScatterLayer(
            id="l", url=GA + "points.arrow", fill_color="color", radius="radius", stroked=True
        )
    ],
    "geoarrow_path": [GeoArrowPathLayer(id="l", url=GA + "lines.arrow", color="color", width=6)],
    "geoarrow_polygon": [
        GeoArrowPolygonLayer(
            id="l", url=GA + "polygons_wkb.parquet", fill_color="color", line_width=3
        )
    ],
    "geoarrow_solid_polygon": [
        GeoArrowSolidPolygonLayer(id="l", url=GA + "polygons.arrow", fill_color=[0, 160, 80])
    ],
    "xyz_raster": [XyzRasterLayer(id="l", url="/tiles/xyz/{z}/{x}/{y}.png", opacity=0.5)],
}


def compare(name: str, actual: Image.Image) -> None:
    path = BASELINES / f"{name}.png"
    if UPDATE or not path.exists():
        BASELINES.mkdir(exist_ok=True)
        actual.save(path)
        if not UPDATE:
            pytest.fail(f"no baseline for {name}; wrote {path}, review and commit it")
        return
    expected = Image.open(path).convert("RGBA")
    assert expected.size == actual.size, f"{name}: size {actual.size} != {expected.size}"
    diff = Image.new("RGBA", actual.size)
    mismatched = pixelmatch(expected, actual, diff, threshold=0.1)
    ratio = mismatched / (actual.size[0] * actual.size[1])
    if ratio > MAX_DIFF_RATIO:
        out = BASELINES.parent / "screenshot-diffs"
        out.mkdir(exist_ok=True)
        actual.save(out / f"{name}.actual.png")
        diff.save(out / f"{name}.diff.png")
        pytest.fail(f"{name}: {ratio:.2%} of pixels differ (see {out})")


@pytest.mark.parametrize("name", sorted(SCENES))
def test_layer_screenshot(name, make_app, open_map):
    app = map_app(make_app, SCENES[name], **BASEMAP)
    m = open_map(app)
    m.wait_status("l")
    m.wait_idle()
    png = m.page.locator("#map").screenshot(animations="disabled")
    compare(name, Image.open(io.BytesIO(png)).convert("RGBA"))
