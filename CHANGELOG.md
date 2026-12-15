# Changelog

All notable changes to the Python-facing API (component props, builders, `layer_ops`,
`DataServer`, the clientside `ops`, event payloads) are recorded here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project uses
[Semantic Versioning](https://semver.org/) (pre-1.0: minor versions may break the API).

## [Unreleased]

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
