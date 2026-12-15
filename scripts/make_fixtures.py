"""Regenerate the committed UI-test fixtures in tests/fixtures/.

The fixtures are tiny, deterministic and designed for pixel assertions: flat
colors in known places, all inside one area (lon 10-11, lat 45-46) so a test
can fit the camera to FIXTURE_BOUNDS and sample known screen positions.

    uv run python scripts/make_fixtures.py

Requires the dev dependency group (rasterio, numpy, pillow,
mapbox-vector-tile). Only EPSG codes deck.gl-raster resolves offline (4326,
3857, UTM) are used, so the UI tests never touch the network.
"""

from __future__ import annotations

import json
import math
from pathlib import Path

import mapbox_vector_tile
import numpy as np
import rasterio
import rasterio.crs
from PIL import Image
from rasterio.transform import from_bounds

OUT = Path(__file__).resolve().parents[1] / "tests" / "fixtures"
BOUNDS = (10.0, 45.0, 11.0, 46.0)  # west, south, east, north
SIZE = 256


def write_cog(name: str, data: np.ndarray, bounds=BOUNDS, nodata=None, crs="EPSG:4326"):
    """Write a (bands, rows, cols) array as a small tiled COG."""
    bands, rows, cols = data.shape
    profile = {
        "driver": "COG",
        "dtype": data.dtype.name,
        "count": bands,
        "height": rows,
        "width": cols,
        "crs": crs,
        "transform": from_bounds(*bounds, cols, rows),
        "blocksize": 128,
        "compress": "deflate",
        "overview_resampling": "nearest",
    }
    if nodata is not None:
        profile["nodata"] = nodata
    if bands == 3 and data.dtype == np.uint8:
        profile["photometric"] = "RGB"
    path = OUT / "cog" / name
    path.parent.mkdir(parents=True, exist_ok=True)
    with rasterio.open(path, "w", **profile) as dst:
        dst.write(data)


def quadrants(nw, ne, sw, se, dtype=np.uint8) -> np.ndarray:
    """3-band image with a flat RGB color per quadrant."""
    img = np.zeros((3, SIZE, SIZE), dtype=dtype)
    h = SIZE // 2
    for (r0, c0), color in (((0, 0), nw), ((0, h), ne), ((h, 0), sw), ((h, h), se)):
        for b in range(3):
            img[b, r0 : r0 + h, c0 : c0 + h] = color[b]
    return img


def rasters() -> None:
    # rgb.tif: red NW, green NE, blue SW, white SE.
    write_cog(
        "rgb.tif",
        quadrants((255, 0, 0), (0, 255, 0), (0, 0, 255), (255, 255, 255)),
    )
    # gray.tif: single band, left half 64, right half 192 (gray rendering).
    gray = np.full((1, SIZE, SIZE), 64, dtype=np.uint8)
    gray[:, :, SIZE // 2 :] = 192
    write_cog("gray.tif", gray)
    # dem.tif: float32, left half 500, right half 2500, a nodata square in
    # the middle. For style (rescale/colormap/nodata) tests.
    dem = np.full((1, SIZE, SIZE), 500.0, dtype=np.float32)
    dem[:, :, SIZE // 2 :] = 2500.0
    q = SIZE // 4
    dem[:, SIZE // 2 - q // 2 : SIZE // 2 + q // 2, SIZE // 2 - q // 2 : SIZE // 2 + q // 2] = -9999
    write_cog("dem.tif", dem, nodata=-9999)
    # Separate uint16 band files of one "scene" for multi-cog: the red band
    # is bright in the west half, green in the north half, blue nowhere.
    red = np.zeros((1, SIZE, SIZE), dtype=np.uint16)
    red[:, :, : SIZE // 2] = 10000
    green = np.zeros((1, SIZE, SIZE), dtype=np.uint16)
    green[:, : SIZE // 2, :] = 10000
    blue = np.zeros((1, SIZE, SIZE), dtype=np.uint16)
    write_cog("band_red.tif", red)
    write_cog("band_green.tif", green)
    write_cog("band_blue.tif", blue)
    # Mosaic: two RGB tiles, west half solid red, east half solid blue.
    half = SIZE // 2
    west = np.zeros((3, SIZE, half), dtype=np.uint8)
    west[0] = 255
    east = np.zeros((3, SIZE, half), dtype=np.uint8)
    east[2] = 255
    write_cog("mosaic_west.tif", west, bounds=(10.0, 45.0, 10.5, 46.0))
    write_cog("mosaic_east.tif", east, bounds=(10.5, 45.0, 11.0, 46.0))


def mosaic_catalogs() -> None:
    """A two-page STAC ItemCollection and a GDAL VRT over the mosaic COGs."""

    def item(item_id, name, bbox, asset="visual"):
        return {
            "type": "Feature",
            "stac_version": "1.0.0",
            "id": item_id,
            "bbox": list(bbox),
            "geometry": {"type": "Polygon", "coordinates": box(*bbox)},
            "properties": {"datetime": "2026-01-01T00:00:00Z"},
            # Relative to the page, as static catalogs commonly are.
            "assets": {asset: {"href": f"../cog/{name}", "type": "image/tiff"}},
            "links": [],
        }

    stac = OUT / "stac"
    stac.mkdir(parents=True, exist_ok=True)
    page1 = {
        "type": "FeatureCollection",
        "features": [item("west", "mosaic_west.tif", (10.0, 45.0, 10.5, 46.0))],
        "links": [{"rel": "next", "href": "page2.json", "type": "application/geo+json"}],
    }
    page2 = {
        "type": "FeatureCollection",
        "features": [
            item("east", "mosaic_east.tif", (10.5, 45.0, 11.0, 46.0)),
            # No "visual" asset: skipped by the layer.
            item("other", "mosaic_west.tif", (10.0, 45.0, 10.5, 46.0), asset="thumbnail"),
        ],
        "links": [],
    }
    (stac / "page1.json").write_text(json.dumps(page1, indent=1) + "\n")
    (stac / "page2.json").write_text(json.dumps(page2, indent=1) + "\n")

    # VRT as gdalbuildvrt writes it: one 256x256 grid over BOUNDS, each file
    # placed by its DstRect.
    srs = rasterio.crs.CRS.from_epsg(4326).to_wkt()
    w, s_, e, n = BOUNDS
    gt = f"{w}, {(e - w) / SIZE}, 0, {n}, 0, {-(n - s_) / SIZE}"
    half = SIZE // 2
    bands = []
    for b, interp in enumerate(("Red", "Green", "Blue"), start=1):
        sources = "".join(
            f"""
    <SimpleSource>
      <SourceFilename relativeToVRT="1">../cog/{name}</SourceFilename>
      <SourceBand>{b}</SourceBand>
      <SrcRect xOff="0" yOff="0" xSize="{half}" ySize="{SIZE}" />
      <DstRect xOff="{x_off}" yOff="0" xSize="{half}" ySize="{SIZE}" />
    </SimpleSource>"""
            for name, x_off in (("mosaic_west.tif", 0), ("mosaic_east.tif", half))
        )
        bands.append(
            f"""  <VRTRasterBand dataType="Byte" band="{b}">
    <ColorInterp>{interp}</ColorInterp>{sources}
  </VRTRasterBand>"""
        )
    vrt = f"""<VRTDataset rasterXSize="{SIZE}" rasterYSize="{SIZE}">
  <SRS>{srs}</SRS>
  <GeoTransform>{gt}</GeoTransform>
{chr(10).join(bands)}
</VRTDataset>
"""
    (OUT / "vrt").mkdir(parents=True, exist_ok=True)
    (OUT / "vrt" / "mosaic.vrt").write_text(vrt)


def box(w, s, e, n):
    return [[[w, s], [e, s], [e, n], [w, n], [w, s]]]


FEATURES = [
    {
        "type": "Feature",
        "id": 1,
        "properties": {"name": "west", "kind": "park"},
        "geometry": {"type": "Polygon", "coordinates": box(10.1, 45.1, 10.4, 45.9)},
    },
    {
        "type": "Feature",
        "id": 2,
        "properties": {"name": "east", "kind": "lake"},
        "geometry": {"type": "Polygon", "coordinates": box(10.6, 45.1, 10.9, 45.9)},
    },
]


def vectors() -> None:
    (OUT / "vector").mkdir(parents=True, exist_ok=True)
    fc = {"type": "FeatureCollection", "features": FEATURES}
    (OUT / "vector" / "polygons.geojson").write_text(json.dumps(fc, indent=1) + "\n")
    # Columnar points for the scatter layer: a 3x3 grid.
    lons, lats, names = [], [], []
    for i, lon in enumerate((10.25, 10.5, 10.75)):
        for j, lat in enumerate((45.25, 45.5, 45.75)):
            lons.append(lon)
            lats.append(lat)
            names.append(f"p{i}{j}")
    (OUT / "vector" / "points.json").write_text(
        json.dumps({"lon": lons, "lat": lats, "name": names}) + "\n"
    )


def lonlat_to_tile(lon, lat, z):
    n = 2**z
    x = (lon + 180) / 360 * n
    lat_r = math.radians(lat)
    y = (1 - math.asinh(math.tan(lat_r)) / math.pi) / 2 * n
    return x, y


def mvt_tiles(max_zoom: int = 8) -> None:
    """Encode FEATURES into MVT tiles covering BOUNDS for zooms 0..max_zoom."""
    extent = 4096
    root = OUT / "mvt"
    for z in range(max_zoom + 1):
        x0, y0 = lonlat_to_tile(BOUNDS[0], BOUNDS[3], z)
        x1, y1 = lonlat_to_tile(BOUNDS[2], BOUNDS[1], z)
        for tx in range(int(x0), int(x1) + 1):
            for ty in range(int(y0), int(y1) + 1):
                feats = []
                for f in FEATURES:
                    ring = []
                    for lon, lat in f["geometry"]["coordinates"][0]:
                        px, py = lonlat_to_tile(lon, lat, z)
                        ring.append((round((px - tx) * extent), round((1 - (py - ty)) * extent)))
                    feats.append(
                        {
                            "geometry": {"type": "Polygon", "coordinates": [ring]},
                            "properties": {**f["properties"], "fid": f["id"]},
                        }
                    )
                data = mapbox_vector_tile.encode(
                    [{"name": "polygons", "features": feats}],
                    default_options={"extents": extent, "y_coord_down": False},
                )
                path = root / str(z) / str(tx) / f"{ty}.pbf"
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(data)


def pngs() -> None:
    (OUT / "tiles").mkdir(parents=True, exist_ok=True)
    # Basemap: light gray with a darker border (shows tile edges).
    base = Image.new("RGB", (256, 256), (230, 230, 230))
    for i in range(256):
        for p in ((i, 0), (0, i)):
            base.putpixel(p, (180, 180, 180))
    base.save(OUT / "tiles" / "basemap.png", optimize=True)
    # XYZ overlay: opaque checkerboard tiles, magenta (even) / cyan (odd).
    Image.new("RGBA", (256, 256), (255, 0, 255, 255)).save(OUT / "tiles" / "xyz_even.png")
    Image.new("RGBA", (256, 256), (0, 255, 255, 255)).save(OUT / "tiles" / "xyz_odd.png")


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    rasters()
    vectors()
    mosaic_catalogs()
    mvt_tiles()
    pngs()
    total = sum(p.stat().st_size for p in OUT.rglob("*") if p.is_file())
    print(f"wrote fixtures to {OUT} ({total / 1024:.0f} KiB)")


if __name__ == "__main__":
    main()
