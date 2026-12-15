import json

import pytest

from dash_deckgl_map import (
    CogLayer,
    GeoJsonLayer,
    MosaicLayer,
    MultiCogLayer,
    MvtLayer,
    RasterStyle,
    ScatterLayer,
    XyzRasterLayer,
)


def test_cog_layer_is_a_plain_json_dict():
    layer = CogLayer(
        id="dem",
        url="https://x/dem.tif",
        opacity=0.5,
        style=RasterStyle(rescale=(0, 3000), colormap="terrain", colormap_reversed=True),
        zoom_to_source=True,
    )
    assert isinstance(layer, dict)
    assert json.loads(json.dumps(layer)) == {
        "type": "cog",
        "id": "dem",
        "url": "https://x/dem.tif",
        "opacity": 0.5,
        "style": {"rescale": [0.0, 3000.0], "colormap": "terrain", "colormapReversed": True},
        "zoomToSource": True,
    }
    assert layer.id == "dem"


def test_none_fields_are_omitted():
    assert set(GeoJsonLayer(id="a", url="/a.geojson")) == {"type", "id", "url"}


@pytest.mark.parametrize("bad", ["", "12", "__basemap__", None, 3])
def test_invalid_ids_rejected(bad):
    with pytest.raises(ValueError):
        CogLayer(id=bad, url="u")


def test_opacity_range():
    with pytest.raises(ValueError, match="opacity"):
        CogLayer(id="a", url="u", opacity=2)


def test_style_validation():
    with pytest.raises(ValueError, match="unknown colormap"):
        RasterStyle(colormap="nope")
    with pytest.raises(ValueError, match="either band or bands"):
        RasterStyle(band=1, bands=[1, 2, 3])
    with pytest.raises(ValueError, match="rescale"):
        RasterStyle(rescale=(1, 1))
    with pytest.raises(ValueError, match="single-band"):
        RasterStyle(bands=[1, 2, 3], colormap="viridis")
    with pytest.raises(ValueError, match="1-based"):
        RasterStyle(band=0)


def test_style_from_plain_dict_is_validated():
    with pytest.raises(ValueError):
        CogLayer(id="a", url="u", style={"colormap": "nope"})
    assert CogLayer(id="a", url="u", style={"rescale": [0, 1]})["style"] == {"rescale": [0.0, 1.0]}


def test_multi_cog_validation():
    urls = {"r": "a.tif", "g": "b.tif"}
    assert MultiCogLayer(id="s", urls=urls, composite={"r": "r", "g": "g"})["type"] == "multi-cog"
    with pytest.raises(ValueError, match="unknown bands"):
        MultiCogLayer(id="s", urls=urls, composite={"r": "nir"})
    with pytest.raises(ValueError, match="composite"):
        MultiCogLayer(id="s", urls=urls, composite={"r": "r"}, style={"band": 1})


def test_mosaic_items_validated():
    with pytest.raises(ValueError, match="bbox"):
        MosaicLayer(id="m", items=[{"url": "a.tif"}])
    layer = MosaicLayer(id="m", items=[{"url": "a.tif", "bbox": (0, 0, 1, 1)}])
    assert layer["items"] == [{"url": "a.tif", "bbox": [0.0, 0.0, 1.0, 1.0]}]


def test_geojson_accepts_geo_interface():
    class Geo:
        __geo_interface__ = {"type": "FeatureCollection", "features": []}

    assert GeoJsonLayer(id="g", data=Geo())["data"] == Geo.__geo_interface__
    with pytest.raises(ValueError, match="exactly one"):
        GeoJsonLayer(id="g")
    with pytest.raises(ValueError, match="r, g, b"):
        GeoJsonLayer(id="g", url="u", fill_color=[300, 0, 0])


def test_tiled_templates_required():
    with pytest.raises(ValueError, match="template"):
        MvtLayer(id="t", url="https://x/tiles.pbf")
    with pytest.raises(ValueError, match="template"):
        XyzRasterLayer(id="t", url="https://x/tile.png")


def test_scatter_columnar_validation():
    assert ScatterLayer(id="p", data={"lon": (1, 2), "lat": (3, 4)})["data"] == {
        "lon": [1, 2],
        "lat": [3, 4],
    }
    with pytest.raises(ValueError, match="same length"):
        ScatterLayer(id="p", data={"lon": [1, 2], "lat": [3]})
    with pytest.raises(ValueError, match="'x'"):
        ScatterLayer(id="p", data={"lon": [1], "lat": [2]}, lon_field="x")
