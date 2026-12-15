import json

import pytest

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


@pytest.mark.parametrize(
    "sources",
    [
        {},
        {"items": [{"url": "a.tif", "bbox": [0, 0, 1, 1]}], "stac_url": "/s.json"},
        {"stac_url": "/s.json", "vrt_url": "/m.vrt"},
    ],
)
def test_mosaic_requires_exactly_one_source(sources):
    with pytest.raises(ValueError, match="exactly one"):
        MosaicLayer(id="m", **sources)


def test_mosaic_stac_and_options_are_camel_case():
    layer = MosaicLayer(
        id="m",
        stac_url="/search?collections=s2",
        stac_asset="red",
        stac_max_items=50,
        extent=(10, 45, 11, 46),
        min_zoom=3,
        max_zoom=14,
        max_cache_size=20,
        concurrency=4,
        zoom_to_source=True,
    )
    assert layer == {
        "type": "mosaic",
        "id": "m",
        "stacUrl": "/search?collections=s2",
        "stacAsset": "red",
        "stacMaxItems": 50,
        "extent": [10.0, 45.0, 11.0, 46.0],
        "minZoom": 3,
        "maxZoom": 14,
        "maxCacheSize": 20,
        "concurrency": 4,
        "zoomToSource": True,
    }
    assert MosaicLayer(id="v", vrt_url="/m.vrt") == {
        "type": "mosaic",
        "id": "v",
        "vrtUrl": "/m.vrt",
    }


@pytest.mark.parametrize(
    "kwargs, match",
    [
        ({"extent": (0, 0, 1)}, "extent"),
        ({"extent": "0,0,1,1"}, "extent"),
        ({"concurrency": 0}, "concurrency"),
        ({"concurrency": True}, "concurrency"),
        ({"stac_max_items": 2.5}, "stac_max_items"),
    ],
)
def test_mosaic_option_validation(kwargs, match):
    with pytest.raises(ValueError, match=match):
        MosaicLayer(id="m", stac_url="/s.json", **kwargs)


def test_mosaic_stac_options_need_stac_url():
    with pytest.raises(ValueError, match="need stac_url"):
        MosaicLayer(id="m", vrt_url="/m.vrt", stac_asset="visual")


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


def test_geoarrow_scatter_constants_and_columns():
    layer = GeoArrowScatterLayer(
        id="pts",
        url="/data/points.arrow",
        geometry_column="geom",
        fill_color="color",
        line_color=(0, 0, 0),
        radius="radius",
        line_width=2,
        stroked=True,
        auto_highlight=False,
    )
    assert layer == {
        "type": "geoarrow-scatter",
        "id": "pts",
        "url": "/data/points.arrow",
        "geometryColumn": "geom",
        "fillColor": "color",
        "lineColor": [0, 0, 0],
        "radius": "radius",
        "lineWidth": 2,
        "stroked": True,
        "autoHighlight": False,
    }


def test_geoarrow_types_and_options():
    assert GeoArrowPathLayer(id="p", url="/l.parquet", format="parquet", color="c", width=3) == {
        "type": "geoarrow-path",
        "id": "p",
        "url": "/l.parquet",
        "format": "parquet",
        "color": "c",
        "width": 3,
    }
    poly = GeoArrowPolygonLayer(
        id="g", url="/p.arrow", fill_color=[1, 2, 3, 4], extruded=True, elevation="height"
    )
    assert poly["type"] == "geoarrow-polygon"
    assert poly["elevation"] == "height" and poly["fillColor"] == [1, 2, 3, 4]
    solid = GeoArrowSolidPolygonLayer(id="s", url="/p.arrow", wireframe=True)
    assert solid == {
        "type": "geoarrow-solid-polygon",
        "id": "s",
        "url": "/p.arrow",
        "wireframe": True,
    }


@pytest.mark.parametrize(
    "kwargs, match",
    [
        ({"url": ""}, "url"),
        ({"url": "/p.arrow", "format": "csv"}, "format"),
        ({"url": "/p.arrow", "fill_color": [1, 2]}, "fill_color"),
        ({"url": "/p.arrow", "fill_color": ""}, "fill_color"),
        ({"url": "/p.arrow", "radius": -1}, "radius"),
        ({"url": "/p.arrow", "radius": [1]}, "radius"),
        ({"url": "/p.arrow", "geometry_column": ""}, "geometry_column"),
    ],
)
def test_geoarrow_validation(kwargs, match):
    with pytest.raises(ValueError, match=match):
        GeoArrowScatterLayer(id="pts", **kwargs)
