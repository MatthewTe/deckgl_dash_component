"""Regenerate the committed UI-test fixtures in tests/fixtures/.

The fixtures are tiny, deterministic and designed for pixel assertions: flat
colors in known places, all inside one area (lon 10-11, lat 45-46) so a test
can fit the camera to FIXTURE_BOUNDS and sample known screen positions.

    uv run python scripts/make_fixtures.py

Requires the dev and fixtures dependency groups (rasterio, numpy, pillow,
mapbox-vector-tile, pyarrow, shapely). Only EPSG codes deck.gl-raster resolves offline (4326,
3857, UTM) are used, so the UI tests never touch the network.
"""

from __future__ import annotations

import json
import math
from pathlib import Path

import mapbox_vector_tile
import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
import rasterio
import rasterio.crs
import shapely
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


# --- GeoArrow -----------------------------------------------------------------
# Interleaved coordinates (FixedSizeList[2]) in .arrow files: the fast path.
COORD = pa.list_(pa.float64(), 2)
GEOARROW_TYPES = {
    "point": COORD,
    "multilinestring": pa.list_(pa.list_(COORD)),
    "multipolygon": pa.list_(pa.list_(pa.list_(COORD))),
}
RGBA = pa.list_(pa.uint8(), 4)


def geo_field(name: str, kind: str, type_=None) -> pa.Field:
    meta = {
        b"ARROW:extension:name": f"geoarrow.{kind}".encode(),
        b"ARROW:extension:metadata": b"{}",
    }
    return pa.field(name, type_ or GEOARROW_TYPES[kind], metadata=meta)


def ring(w, s, e, n, ccw=True):
    pts = [[w, s], [e, s], [e, n], [w, n], [w, s]]
    return pts if ccw else pts[::-1]


# Points: west red, middle green, east blue, on lat 45.5.
POINTS = [
    ("west", 1, (10.25, 45.5), (255, 0, 0, 255), 10.0),
    ("middle", 2, (10.5, 45.5), (0, 255, 0, 255), 20.0),
    ("east", 3, (10.75, 45.5), (0, 0, 255, 255), 30.0),
]
# Lines: one red line at lat 45.25; a blue two-part MultiLineString at lat 45.75.
LINES = [
    ("south", [[[10.1, 45.25], [10.9, 45.25]]], (255, 0, 0, 255)),
    ("north", [[[10.1, 45.75], [10.4, 45.75]], [[10.6, 45.75], [10.9, 45.75]]], (0, 0, 255, 255)),
]
# Polygons: west square with a hole (a Polygon); east MultiPolygon of two squares.
POLYGONS = [
    (
        "west",
        [[ring(10.1, 45.1, 10.45, 45.9), ring(10.2, 45.4, 10.35, 45.6, ccw=False)]],
        (255, 0, 0, 255),
    ),
    ("east", [[ring(10.55, 45.1, 10.9, 45.4)], [ring(10.55, 45.6, 10.9, 45.9)]], (0, 0, 255, 255)),
]


def write_ipc(path: Path, batches: list[pa.RecordBatch], stream=False, compression=None):
    opts = pa.ipc.IpcWriteOptions(compression=compression)
    with pa.OSFile(str(path), "wb") as sink:
        new = pa.ipc.new_stream if stream else pa.ipc.new_file
        with new(sink, batches[0].schema, options=opts) as writer:
            for b in batches:
                writer.write_batch(b)


def geoarrow() -> None:
    out = OUT / "geoarrow"
    out.mkdir(parents=True, exist_ok=True)
    pt_schema = pa.schema(
        [
            pa.field("name", pa.string()),
            pa.field("id", pa.int64()),
            pa.field("color", RGBA),
            pa.field("radius", pa.float32()),
            geo_field("geometry", "point"),
        ]
    )
    points = pa.RecordBatch.from_pylist(
        [
            {"name": n, "id": i, "color": list(c), "radius": r, "geometry": list(xy)}
            for n, i, xy, c, r in POINTS
        ],
        schema=pt_schema,
    )
    write_ipc(out / "points.arrow", [points])
    write_ipc(out / "points_compressed.arrow", [points], compression="lz4")
    # A stream of three one-point batches along lon 10.5.
    batches = [
        pa.RecordBatch.from_pylist(
            [
                {
                    "name": f"b{k}",
                    "id": k,
                    "color": [255, 0, 255, 255],
                    "radius": 12.0,
                    "geometry": [10.5, lat],
                }
            ],
            schema=pt_schema,
        )
        for k, lat in enumerate((45.25, 45.5, 45.75))
    ]
    write_ipc(out / "points_batches.arrow", batches, stream=True)

    lines = pa.RecordBatch.from_pylist(
        [{"name": n, "color": list(c), "geometry": g} for n, g, c in LINES],
        schema=pa.schema(
            [
                pa.field("name", pa.string()),
                pa.field("color", RGBA),
                geo_field("geometry", "multilinestring"),
            ]
        ),
    )
    write_ipc(out / "lines.arrow", [lines])

    polys = pa.RecordBatch.from_pylist(
        [{"name": n, "color": list(c), "geometry": g} for n, g, c in POLYGONS],
        schema=pa.schema(
            [
                pa.field("name", pa.string()),
                pa.field("color", RGBA),
                geo_field("geometry", "multipolygon"),
            ]
        ),
    )
    write_ipc(out / "polygons.arrow", [polys])

    # GeoParquet 1.0 with WKB: west as a Polygon, east as a MultiPolygon.
    shapes = [
        shapely.Polygon(POLYGONS[0][1][0][0], holes=POLYGONS[0][1][0][1:]),
        shapely.MultiPolygon([shapely.Polygon(p[0]) for p in POLYGONS[1][1]]),
    ]
    wkb_table = pa.table(
        {
            "name": [p[0] for p in POLYGONS],
            "color": pa.array([list(p[2]) for p in POLYGONS], type=RGBA),
            "geometry": pa.array(shapely.to_wkb(shapes, flavor="iso"), type=pa.binary()),
        }
    )
    geo = {
        "version": "1.0.0",
        "primary_column": "geometry",
        "columns": {"geometry": {"encoding": "WKB", "geometry_types": ["Polygon", "MultiPolygon"]}},
    }
    wkb_table = wkb_table.replace_schema_metadata({b"geo": json.dumps(geo).encode()})
    pq.write_table(wkb_table, out / "polygons_wkb.parquet")

    # GeoParquet 1.1 native encoding: separated (struct x/y) coordinates.
    xy = pa.struct([("x", pa.float64()), ("y", pa.float64())])
    mp_sep = pa.list_(pa.list_(pa.list_(xy)))
    native_geom = [
        [[[{"x": x, "y": y} for x, y in r] for r in poly] for poly in g] for _, g, _ in POLYGONS
    ]
    native = pa.table(
        {
            "name": [p[0] for p in POLYGONS],
            "color": pa.array([list(p[2]) for p in POLYGONS], type=RGBA),
            "geometry": pa.array(native_geom, type=mp_sep),
        }
    )
    geo = {
        "version": "1.1.0",
        "primary_column": "geometry",
        "columns": {"geometry": {"encoding": "multipolygon", "geometry_types": ["MultiPolygon"]}},
    }
    native = native.replace_schema_metadata({b"geo": json.dumps(geo).encode()})
    pq.write_table(native, out / "polygons_native.parquet")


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
    geoarrow()
    mvt_tiles()
    pngs()
    total = sum(p.stat().st_size for p in OUT.rglob("*") if p.is_file())
    print(f"wrote fixtures to {OUT} ({total / 1024:.0f} KiB)")


if __name__ == "__main__":
    main()
