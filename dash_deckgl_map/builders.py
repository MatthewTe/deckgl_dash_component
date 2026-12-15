"""Typed builders for DeckMap layer specs.

Each builder is a ``dict`` subclass, so it is JSON-serializable as-is and can
go straight into ``DeckMap(layers=...)``, a ``dash.Patch`` or a callback
return value. Keyword arguments are snake_case and become the camelCase keys
the component reads. Invalid arguments raise ``ValueError`` immediately, in
Python, instead of failing later in the browser.

    from dash_deckgl_map import CogLayer, GeoJsonLayer, RasterStyle, layer_ops

    layers = layer_ops.to_dict([
        CogLayer(id="dem", url="https://.../dem.tif",
                 style=RasterStyle(rescale=(0, 3000), colormap="terrain")),
        GeoJsonLayer(id="aoi", url="/assets/aoi.geojson", filled=False),
    ])
    DeckMap(id="map", layers=layers)
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from typing import Any

from .colormaps import COLORMAPS

__all__ = [
    "LayerSpec",
    "RasterStyle",
    "CogLayer",
    "MultiCogLayer",
    "MosaicLayer",
    "GeoJsonLayer",
    "MvtLayer",
    "ScatterLayer",
    "XyzRasterLayer",
    "GeoArrowScatterLayer",
    "GeoArrowPathLayer",
    "GeoArrowPolygonLayer",
    "GeoArrowSolidPolygonLayer",
    "camel",
]

_CAMEL_RE = re.compile(r"_([a-z0-9])")


def camel(name: str) -> str:
    """``line_width_pixels`` -> ``lineWidthPixels`` (camelCase is unchanged)."""
    return _CAMEL_RE.sub(lambda m: m.group(1).upper(), name)


def _check_id(layer_id: Any) -> str:
    if not isinstance(layer_id, str) or not layer_id:
        raise ValueError(f"layer id must be a non-empty string, got {layer_id!r}")
    if layer_id.isdigit():
        # JS objects order integer-like keys first, which would silently
        # change the default draw order of the `layers` dict.
        raise ValueError(f"layer id must not be integer-like, got {layer_id!r}")
    if layer_id.startswith("__"):
        raise ValueError(f"layer ids starting with '__' are reserved, got {layer_id!r}")
    return layer_id


def _check_color(name: str, value: Any) -> list[int] | None:
    if value is None:
        return None
    if (
        not isinstance(value, Sequence)
        or isinstance(value, str)
        or len(value) not in (3, 4)
        or not all(isinstance(c, (int, float)) and 0 <= c <= 255 for c in value)
    ):
        raise ValueError(f"{name} must be [r, g, b] or [r, g, b, a] with values 0-255")
    return [int(c) for c in value]


def _check_range(name: str, value: Any) -> list[float]:
    if (
        not isinstance(value, Sequence)
        or len(value) != 2
        or not all(isinstance(v, (int, float)) for v in value)
    ):
        raise ValueError(f"{name} must be a (min, max) pair of numbers, got {value!r}")
    if value[0] == value[1]:
        raise ValueError(f"{name} min and max must differ, got {value!r}")
    return [float(value[0]), float(value[1])]


def _clean(fields: Mapping[str, Any]) -> dict[str, Any]:
    return {camel(k): v for k, v in fields.items() if v is not None}


class LayerSpec(dict):
    """Base class: common fields shared by every layer type.

    Args:
        id: Unique layer id; also its key in the ``layers`` dict.
        opacity: 0-1.
        visible: Show/hide without removing (keeps loaded data).
        pickable: Whether clicks/hovers report this layer. Default True.
        attribution: Text shown in the map's attribution box.
    """

    type: str = ""

    def __init__(
        self,
        *,
        id: str,
        opacity: float | None = None,
        visible: bool | None = None,
        pickable: bool | None = None,
        attribution: str | None = None,
        **fields: Any,
    ) -> None:
        _check_id(id)
        if opacity is not None and not 0 <= opacity <= 1:
            raise ValueError(f"opacity must be between 0 and 1, got {opacity!r}")
        super().__init__(
            type=self.type,
            id=id,
            **_clean(
                {
                    "opacity": opacity,
                    "visible": visible,
                    "pickable": pickable,
                    "attribution": attribution,
                    **fields,
                }
            ),
        )

    @property
    def id(self) -> str:
        return self["id"]


class RasterStyle(dict):
    """GPU styling for raster layers. Changing it never refetches tiles.

    Args:
        band: 1-based band index to show (single-band rendering). Default 1
            when ``colormap`` or ``rescale`` is set without ``bands``.
        bands: 1-based band indices for [r, g, b] (``cog`` only).
        rescale: ``(min, max)`` in data units, mapped to the 0-1 display
            range. For multi-band, one pair applied to all bands.
        colormap: Colormap name (see ``dash_deckgl_map.COLORMAPS``); single
            band only.
        colormap_reversed: Reverse the colormap.
        nodata: Pixels equal to this value (data units) are transparent.
            Overrides the file's own nodata value.
    """

    def __init__(
        self,
        *,
        band: int | None = None,
        bands: Sequence[int] | None = None,
        rescale: Sequence[float] | None = None,
        colormap: str | None = None,
        colormap_reversed: bool | None = None,
        nodata: float | None = None,
    ) -> None:
        if band is not None and bands is not None:
            raise ValueError("pass either band or bands, not both")
        if band is not None and (not isinstance(band, int) or band < 1):
            raise ValueError(f"band is 1-based and must be >= 1, got {band!r}")
        if bands is not None:
            bands = list(bands)
            if len(bands) != 3 or not all(isinstance(b, int) and b >= 1 for b in bands):
                raise ValueError(f"bands must be three 1-based band indices, got {bands!r}")
        if colormap is not None:
            if colormap not in COLORMAPS:
                raise ValueError(f"unknown colormap {colormap!r}; see dash_deckgl_map.COLORMAPS")
            if bands is not None:
                raise ValueError("colormap applies to single-band rendering, not bands")
        super().__init__(
            _clean(
                {
                    "band": band,
                    "bands": bands,
                    "rescale": _check_range("rescale", rescale) if rescale is not None else None,
                    "colormap": colormap,
                    "colormap_reversed": colormap_reversed,
                    "nodata": nodata,
                }
            )
        )


def _style(style: Mapping[str, Any] | None) -> dict | None:
    if style is None:
        return None
    if isinstance(style, RasterStyle):
        return dict(style)
    return dict(RasterStyle(**{k: v for k, v in style.items()}))


_TILE_DOC = """
        max_requests: Max concurrent tile requests.
        debounce_time: ms to wait after the camera stops before loading tiles.
        min_zoom / max_zoom: Zoom range in which tiles are requested."""


class CogLayer(LayerSpec):
    """One Cloud-Optimized GeoTIFF, read and rendered in the browser.

    Args:
        url: URL of the COG (must allow CORS range requests).
        style: ``RasterStyle`` (rescale, colormap, band(s), nodata). Without
            one, the file's own interpretation (RGB, gray, palette) is used;
            unstyled rendering supports unsigned-integer data only.
        zoom_to_source: Fly to the raster's bounds when its header loads.
    """

    type = "cog"

    def __init__(
        self,
        *,
        id: str,
        url: str,
        style: Mapping[str, Any] | None = None,
        zoom_to_source: bool | None = None,
        max_requests: int | None = None,
        debounce_time: int | None = None,
        **common: Any,
    ) -> None:
        if not isinstance(url, str) or not url:
            raise ValueError("CogLayer requires a url")
        super().__init__(
            id=id,
            url=url,
            style=_style(style),
            zoom_to_source=zoom_to_source,
            max_requests=max_requests,
            debounce_time=debounce_time,
            **common,
        )


class MultiCogLayer(LayerSpec):
    """One scene stored as one COG per band (e.g. Sentinel-2 band files).

    Args:
        urls: ``{band_name: url}``.
        composite: ``{"r": name, "g": name, "b": name}`` (``"a"`` optional);
            a single ``{"r": name}`` renders one band (use with a colormap).
        style: ``RasterStyle`` with ``rescale``, ``nodata`` and, for a
            single-band composite, ``colormap``.
        resampling: ``"linear"`` (default) or ``"nearest"``.
        zoom_to_source: Fly to the scene's bounds once known.
    """

    type = "multi-cog"

    def __init__(
        self,
        *,
        id: str,
        urls: Mapping[str, str],
        composite: Mapping[str, str],
        style: Mapping[str, Any] | None = None,
        resampling: str | None = None,
        zoom_to_source: bool | None = None,
        max_requests: int | None = None,
        debounce_time: int | None = None,
        **common: Any,
    ) -> None:
        if not urls or not all(isinstance(v, str) and v for v in urls.values()):
            raise ValueError("MultiCogLayer requires urls: {band_name: url}")
        if "r" not in composite:
            raise ValueError("composite requires at least an 'r' band")
        unknown = [v for v in composite.values() if v not in urls]
        if unknown:
            raise ValueError(f"composite references unknown bands: {unknown}")
        if resampling not in (None, "linear", "nearest"):
            raise ValueError("resampling must be 'linear' or 'nearest'")
        s = _style(style)
        if s and ("band" in s or "bands" in s):
            raise ValueError("MultiCogLayer selects bands with composite, not style band(s)")
        super().__init__(
            id=id,
            urls=dict(urls),
            composite=dict(composite),
            style=s,
            resampling=resampling,
            zoom_to_source=zoom_to_source,
            max_requests=max_requests,
            debounce_time=debounce_time,
            **common,
        )


def _check_positive_int(name: str, value: Any) -> int | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise ValueError(f"{name} must be a positive integer, got {value!r}")
    return value


def _check_bbox(name: str, value: Any) -> list[float] | None:
    if value is None:
        return None
    if (
        not isinstance(value, Sequence)
        or isinstance(value, str)
        or len(value) != 4
        or not all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in value)
    ):
        raise ValueError(f"{name} must be [west, south, east, north], got {value!r}")
    return [float(v) for v in value]


class MosaicLayer(LayerSpec):
    """Many COGs drawn as one layer, e.g. the results of a STAC search.

    Give exactly one item source:

    - ``items``: ``[{"url": ..., "bbox": [west, south, east, north], "id"?: ...}]``
      sent with the layer. Fine for tens of items.
    - ``stac_url``: a GET URL returning a STAC ItemCollection (a ``/search?...``
      URL or a static ``items.json``). The browser fetches it, follows ``next``
      links up to ``stac_max_items``, and draws each item's ``stac_asset``.
    - ``vrt_url``: a GDAL VRT mosaic (``gdalbuildvrt``); the browser reads the
      source files and their footprints from it.

    Only items whose bbox is in view (and overlaps ``extent``, if given) are
    opened.

    Args:
        style: ``RasterStyle`` applied to every item.
        extent: ``[west, south, east, north]``; items outside it are never loaded.
        min_zoom, max_zoom: zoom range in which items are loaded.
        max_cache_size: how many opened item sources to keep.
        max_requests: cap on item opens in flight.
        concurrency: HTTP requests per origin for this layer (default: 6,
            shared by all layers).
        zoom_to_source: fly to the items' combined bounds once they are known.
    """

    type = "mosaic"

    def __init__(
        self,
        *,
        id: str,
        items: Sequence[Mapping[str, Any]] | None = None,
        stac_url: str | None = None,
        stac_asset: str | None = None,
        stac_max_items: int | None = None,
        vrt_url: str | None = None,
        style: Mapping[str, Any] | None = None,
        extent: Sequence[float] | None = None,
        min_zoom: float | None = None,
        max_zoom: float | None = None,
        max_cache_size: int | None = None,
        max_requests: int | None = None,
        concurrency: int | None = None,
        zoom_to_source: bool | None = None,
        **common: Any,
    ) -> None:
        given = [
            n
            for n, v in (("items", items), ("stac_url", stac_url), ("vrt_url", vrt_url))
            if v is not None
        ]
        if len(given) != 1:
            raise ValueError("MosaicLayer requires exactly one of items, stac_url or vrt_url")
        clean_items = None
        if items is not None:
            clean_items = []
            for i, item in enumerate(items):
                if not isinstance(item.get("url"), str):
                    raise ValueError(f"mosaic item {i} requires a url")
                bbox = _check_bbox(f"mosaic item {i} bbox", item.get("bbox"))
                if bbox is None:
                    raise ValueError(f"mosaic item {i} requires bbox [west, south, east, north]")
                clean_items.append({**item, "bbox": bbox})
            if not clean_items:
                raise ValueError("MosaicLayer requires at least one item")
        for name, value in (("stac_url", stac_url), ("vrt_url", vrt_url)):
            if value is not None and (not isinstance(value, str) or not value):
                raise ValueError(f"{name} must be a non-empty string")
        if (stac_asset is not None or stac_max_items is not None) and stac_url is None:
            raise ValueError("stac_asset and stac_max_items need stac_url")
        super().__init__(
            id=id,
            items=clean_items,
            stac_url=stac_url,
            stac_asset=stac_asset,
            stac_max_items=_check_positive_int("stac_max_items", stac_max_items),
            vrt_url=vrt_url,
            style=_style(style),
            extent=_check_bbox("extent", extent),
            min_zoom=min_zoom,
            max_zoom=max_zoom,
            max_cache_size=_check_positive_int("max_cache_size", max_cache_size),
            max_requests=_check_positive_int("max_requests", max_requests),
            concurrency=_check_positive_int("concurrency", concurrency),
            zoom_to_source=zoom_to_source,
            **common,
        )


def _vector_style(
    fill_color: Any,
    line_color: Any,
    highlight_color: Any,
) -> dict[str, Any]:
    return {
        "fill_color": _check_color("fill_color", fill_color),
        "line_color": _check_color("line_color", line_color),
        "highlight_color": _check_color("highlight_color", highlight_color),
    }


class GeoJsonLayer(LayerSpec):
    """Vector features from a GeoJSON URL or a small inline FeatureCollection.

    Prefer ``url`` (a static file, or ``DataServer.register``) for anything
    beyond a few hundred features: the browser fetches it directly and the
    data never goes through a Dash callback.

    Args:
        url / data: Exactly one. ``data`` may be any object with
            ``__geo_interface__`` (e.g. a GeoDataFrame).
        fill_color / line_color / highlight_color: [r, g, b(, a)].
        line_width_pixels / point_radius_pixels: Sizes in pixels.
        filled / stroked: Draw polygon fills / outlines.
        auto_highlight: Highlight the hovered feature (GPU only, no Dash
            traffic). Default True.
    """

    type = "geojson"

    def __init__(
        self,
        *,
        id: str,
        url: str | None = None,
        data: Any = None,
        fill_color: Sequence[int] | None = None,
        line_color: Sequence[int] | None = None,
        highlight_color: Sequence[int] | None = None,
        line_width_pixels: float | None = None,
        point_radius_pixels: float | None = None,
        filled: bool | None = None,
        stroked: bool | None = None,
        auto_highlight: bool | None = None,
        **common: Any,
    ) -> None:
        if (url is None) == (data is None):
            raise ValueError("GeoJsonLayer requires exactly one of url or data")
        if data is not None and hasattr(data, "__geo_interface__"):
            data = data.__geo_interface__
        super().__init__(
            id=id,
            url=url,
            data=data,
            line_width_pixels=line_width_pixels,
            point_radius_pixels=point_radius_pixels,
            filled=filled,
            stroked=stroked,
            auto_highlight=auto_highlight,
            **_vector_style(fill_color, line_color, highlight_color),
            **common,
        )


class MvtLayer(LayerSpec):
    """Mapbox Vector Tiles from an XYZ URL template (``.../{z}/{x}/{y}.pbf``).

    Use for vector data too large for one GeoJSON file.

    Args:
        url: Tile URL template.
        min_zoom / max_zoom: Zoom range the tile source provides.
        unique_id_property: Feature property identifying a feature across
            tiles (used for highlighting).
        Styling arguments as for ``GeoJsonLayer``.
    """

    type = "mvt"

    def __init__(
        self,
        *,
        id: str,
        url: str,
        min_zoom: int | None = None,
        max_zoom: int | None = None,
        fill_color: Sequence[int] | None = None,
        line_color: Sequence[int] | None = None,
        highlight_color: Sequence[int] | None = None,
        line_width_pixels: float | None = None,
        point_radius_pixels: float | None = None,
        filled: bool | None = None,
        stroked: bool | None = None,
        auto_highlight: bool | None = None,
        unique_id_property: str | None = None,
        max_requests: int | None = None,
        **common: Any,
    ) -> None:
        if not isinstance(url, str) or "{z}" not in url:
            raise ValueError("MvtLayer requires a url template containing {z}, {x}, {y}")
        super().__init__(
            id=id,
            url=url,
            min_zoom=min_zoom,
            max_zoom=max_zoom,
            line_width_pixels=line_width_pixels,
            point_radius_pixels=point_radius_pixels,
            filled=filled,
            stroked=stroked,
            auto_highlight=auto_highlight,
            unique_id_property=unique_id_property,
            max_requests=max_requests,
            **_vector_style(fill_color, line_color, highlight_color),
            **common,
        )


class ScatterLayer(LayerSpec):
    """Points (circles) from inline data or a JSON URL.

    Args:
        data: Columnar ``{"lon": [...], "lat": [...], ...}`` (compact; preferred
            for inline data) or a list of records ``[{"lon":.., "lat":..}]``.
        url: URL returning either of those shapes as JSON.
        lon_field / lat_field: Column names. Default "lon" / "lat".
        fill_color / line_color / highlight_color: [r, g, b(, a)].
        radius_pixels: Circle radius. Default 5.
        line_width_pixels: Outline width (requires ``stroked=True``).
        stroked: Draw outlines.
        auto_highlight: Highlight the hovered point. Default True.
    """

    type = "scatter"

    def __init__(
        self,
        *,
        id: str,
        data: Any = None,
        url: str | None = None,
        lon_field: str | None = None,
        lat_field: str | None = None,
        fill_color: Sequence[int] | None = None,
        line_color: Sequence[int] | None = None,
        highlight_color: Sequence[int] | None = None,
        radius_pixels: float | None = None,
        line_width_pixels: float | None = None,
        stroked: bool | None = None,
        auto_highlight: bool | None = None,
        **common: Any,
    ) -> None:
        if (url is None) == (data is None):
            raise ValueError("ScatterLayer requires exactly one of url or data")
        if isinstance(data, Mapping):
            lon, lat = lon_field or "lon", lat_field or "lat"
            if lon not in data or lat not in data:
                raise ValueError(f"columnar data requires {lon!r} and {lat!r} columns")
            lengths = {len(v) for v in data.values()}
            if len(lengths) > 1:
                raise ValueError("all columns in columnar data must have the same length")
            data = {k: list(v) for k, v in data.items()}
        elif data is not None:
            data = list(data)
        super().__init__(
            id=id,
            data=data,
            url=url,
            lon_field=lon_field,
            lat_field=lat_field,
            radius_pixels=radius_pixels,
            line_width_pixels=line_width_pixels,
            stroked=stroked,
            auto_highlight=auto_highlight,
            **_vector_style(fill_color, line_color, highlight_color),
            **common,
        )


class XyzRasterLayer(LayerSpec):
    """A tiled raster overlay from an XYZ URL template (PNG/JPEG/WebP tiles).

    Args:
        url: Template with ``{z}``, ``{x}``, ``{y}``.
        tile_size: Tile size in pixels. Default 256.
        min_zoom / max_zoom: Zoom range the tile source provides.
    """

    type = "xyz-raster"

    def __init__(
        self,
        *,
        id: str,
        url: str,
        tile_size: int | None = None,
        min_zoom: int | None = None,
        max_zoom: int | None = None,
        max_requests: int | None = None,
        **common: Any,
    ) -> None:
        if not isinstance(url, str) or "{z}" not in url:
            raise ValueError("XyzRasterLayer requires a url template containing {z}, {x}, {y}")
        super().__init__(
            id=id,
            url=url,
            tile_size=tile_size,
            min_zoom=min_zoom,
            max_zoom=max_zoom,
            max_requests=max_requests,
            **common,
        )


# --- GeoArrow -------------------------------------------------------------------

ColorOrColumn = Sequence[int] | str | None
NumberOrColumn = float | str | None


def _color_or_column(name: str, value: Any) -> list[int] | str | None:
    if isinstance(value, str):
        if not value:
            raise ValueError(f"{name} column name must be non-empty")
        return value
    return _check_color(name, value)


def _number_or_column(name: str, value: Any) -> float | str | None:
    if value is None:
        return None
    if isinstance(value, str):
        if not value:
            raise ValueError(f"{name} column name must be non-empty")
        return value
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value < 0:
        raise ValueError(f"{name} must be a non-negative number or a column name, got {value!r}")
    return value


class _GeoArrowLayer(LayerSpec):
    """Shared fields of the GeoArrow layers (see their docstrings)."""

    def __init__(
        self,
        *,
        id: str,
        url: str,
        format: str | None = None,
        geometry_column: str | None = None,
        auto_highlight: bool | None = None,
        highlight_color: Sequence[int] | None = None,
        **fields: Any,
    ) -> None:
        if not isinstance(url, str) or not url:
            raise ValueError(f"{type(self).__name__} requires a non-empty url")
        if format is not None and format not in ("auto", "arrow", "parquet"):
            raise ValueError(f'format must be "auto", "arrow" or "parquet", got {format!r}')
        if geometry_column is not None and (
            not isinstance(geometry_column, str) or not geometry_column
        ):
            raise ValueError("geometry_column must be a non-empty string")
        super().__init__(
            id=id,
            url=url,
            format=format,
            geometry_column=geometry_column,
            auto_highlight=auto_highlight,
            highlight_color=_check_color("highlight_color", highlight_color),
            **fields,
        )


_GEOARROW_DOC = """
    Data comes from ``url``, fetched by the browser: Arrow IPC (file or stream
    format, uncompressed) or GeoParquet, detected from the content (or set
    ``format="arrow"`` / ``"parquet"``). The URL can be a static file or a
    route in the Dash app (e.g. one that queries PostGIS and streams Arrow).
    The geometry may be native GeoArrow or WKB; WKB is decoded in the browser
    on load (see docs/LAYERS.md for its cost and limits).

    Accessors (colors, sizes) take a constant or the name of an Arrow column:
    colors need a ``FixedSizeList<uint8>[3 or 4]`` column, sizes a numeric one.
    Changing them never refetches the data.

    Common args:
        url: Arrow IPC or GeoParquet URL.
        format: ``"auto"`` (default), ``"arrow"`` or ``"parquet"``.
        geometry_column: Geometry column; default: auto-detected (GeoArrow
            extension type, GeoParquet metadata, or a binary ``geometry`` /
            ``geom`` / ``wkb_geometry`` column, as WKB).
        auto_highlight / highlight_color: GPU hover highlight (default on).
"""


class GeoArrowScatterLayer(_GeoArrowLayer):
    """Points (Point / MultiPoint geometry) drawn from Arrow data.

    Args:
        fill_color, line_color: RGBA constant or color column.
        radius: Radius in pixels, or a numeric column. Default 5.
        line_width: Outline width in pixels, or a numeric column.
        filled, stroked: Draw fill / outline (default fill only).
    """

    type = "geoarrow-scatter"

    def __init__(
        self,
        *,
        id: str,
        url: str,
        fill_color: ColorOrColumn = None,
        line_color: ColorOrColumn = None,
        radius: NumberOrColumn = None,
        line_width: NumberOrColumn = None,
        filled: bool | None = None,
        stroked: bool | None = None,
        **common: Any,
    ) -> None:
        super().__init__(
            id=id,
            url=url,
            fill_color=_color_or_column("fill_color", fill_color),
            line_color=_color_or_column("line_color", line_color),
            radius=_number_or_column("radius", radius),
            line_width=_number_or_column("line_width", line_width),
            filled=filled,
            stroked=stroked,
            **common,
        )


class GeoArrowPathLayer(_GeoArrowLayer):
    """Lines (LineString / MultiLineString geometry) drawn from Arrow data.

    Args:
        color: RGBA constant or color column.
        width: Width in pixels, or a numeric column. Default 2.
    """

    type = "geoarrow-path"

    def __init__(
        self,
        *,
        id: str,
        url: str,
        color: ColorOrColumn = None,
        width: NumberOrColumn = None,
        **common: Any,
    ) -> None:
        super().__init__(
            id=id,
            url=url,
            color=_color_or_column("color", color),
            width=_number_or_column("width", width),
            **common,
        )


class GeoArrowPolygonLayer(_GeoArrowLayer):
    """Polygons (Polygon / MultiPolygon geometry) with fill and outline.

    Args:
        fill_color, line_color: RGBA constant or color column.
        line_width: Outline width in pixels, or a numeric column.
        filled, stroked: Draw fill / outline (default both).
        extruded: Extrude to 3D using ``elevation``.
        elevation: Height in meters, or a numeric column.
    """

    type = "geoarrow-polygon"

    def __init__(
        self,
        *,
        id: str,
        url: str,
        fill_color: ColorOrColumn = None,
        line_color: ColorOrColumn = None,
        line_width: NumberOrColumn = None,
        filled: bool | None = None,
        stroked: bool | None = None,
        extruded: bool | None = None,
        elevation: NumberOrColumn = None,
        **common: Any,
    ) -> None:
        super().__init__(
            id=id,
            url=url,
            fill_color=_color_or_column("fill_color", fill_color),
            line_color=_color_or_column("line_color", line_color),
            line_width=_number_or_column("line_width", line_width),
            filled=filled,
            stroked=stroked,
            extruded=extruded,
            elevation=_number_or_column("elevation", elevation),
            **common,
        )


class GeoArrowSolidPolygonLayer(_GeoArrowLayer):
    """Filled polygons only (no outline pass): the fastest polygon layer.

    Args:
        fill_color: RGBA constant or color column.
        line_color: Wireframe color (with ``extruded`` and ``wireframe``).
        extruded, wireframe: 3D extrusion and its wireframe.
        elevation: Height in meters, or a numeric column.
    """

    type = "geoarrow-solid-polygon"

    def __init__(
        self,
        *,
        id: str,
        url: str,
        fill_color: ColorOrColumn = None,
        line_color: ColorOrColumn = None,
        extruded: bool | None = None,
        wireframe: bool | None = None,
        elevation: NumberOrColumn = None,
        **common: Any,
    ) -> None:
        super().__init__(
            id=id,
            url=url,
            fill_color=_color_or_column("fill_color", fill_color),
            line_color=_color_or_column("line_color", line_color),
            extruded=extruded,
            wireframe=wireframe,
            elevation=_number_or_column("elevation", elevation),
            **common,
        )


for _cls in (
    GeoArrowScatterLayer,
    GeoArrowPathLayer,
    GeoArrowPolygonLayer,
    GeoArrowSolidPolygonLayer,
):
    _cls.__doc__ = (_cls.__doc__ or "").rstrip() + "\n" + _GEOARROW_DOC


for _cls in (CogLayer, MultiCogLayer, MosaicLayer):
    if _cls.__doc__:
        _cls.__doc__ = _cls.__doc__.rstrip() + _TILE_DOC + "\n"
