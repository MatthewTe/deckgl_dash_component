# Changelog

All notable changes to the Python-facing API (component props, builders, `layer_ops`,
`DataServer`, the clientside `ops`, event payloads) are recorded here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project uses
[Semantic Versioning](https://semver.org/) (pre-1.0: minor versions may break the API).

## [Unreleased]

### Added
- `MosaicLayer(stac_url=..., stac_asset=..., stac_max_items=...)`: the browser loads the
  items from a STAC ItemCollection URL and follows `next` links.
- `MosaicLayer(vrt_url=...)`: items from a GDAL VRT mosaic.
- `MosaicLayer` options `extent`, `min_zoom`, `max_zoom`, `max_cache_size`, `concurrency`,
  `zoom_to_source`.

### Changed
- `MosaicLayer` `items` is optional; exactly one of `items`, `stac_url` or `vrt_url` is
  required.

### Fixed
- Mosaic items without an `id` are keyed by URL rather than position, so replacing the item
  list can't reuse another item's opened COG.

### Dependencies
- `@developmentseed/geotiff` 0.10.0 is now a direct dependency (it was already installed
  through deck.gl-geotiff).

## [0.1.0]

### Added
- `DeckMap` component: `layers` dict keyed by id, `layerOrder`, `basemap` /
  `basemapAttribution`, `initialViewState`, `viewState`, `fitBounds` / `fitBoundsOptions`,
  `enableEvents` (`click`, `hover`, `viewState`, `layerStatus`), `clickInfo`, `hoverInfo`,
  `layerStatus`, `hoverThrottleMs`, `viewStateDebounceMs`, `controller`, `showAttribution`,
  `style`, `className`.
- Layer types: `cog`, `multi-cog`, `mosaic`, `geojson`, `mvt`, `scatter`, `xyz-raster`,
  with Python builders `CogLayer`, `MultiCogLayer`, `MosaicLayer`, `GeoJsonLayer`,
  `MvtLayer`, `ScatterLayer`, `XyzRasterLayer`.
- Raster `style` (`RasterStyle`): `band`, `bands`, `rescale`, `colormap`,
  `colormapReversed`, `nodata`.
- `layer_ops`: `to_dict`, `add`, `update`, `remove`, `reorder`.
- Clientside `window.dash_deckgl_map.ops`: `add`, `update`, `unset`, `remove`, `patch()`.
- `DataServer` for serving in-memory data by URL.
- `COLORMAPS`, `colormap_stops`.

### Dependencies
- deck.gl 9.4.2, luma.gl 9.4.2, @developmentseed/deck.gl-raster and deck.gl-geotiff 0.10.0.
