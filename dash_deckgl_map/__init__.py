"""dash_deckgl_map: a deck.gl map component for Plotly Dash.

The ``DeckMap`` class is generated from the TypeScript component by
``npm run build``. Layer builders, Patch helpers and the data server are
hand-written in this package.
"""

import json as _json
import mimetypes as _mimetypes
import os as _os

import dash as _dash  # noqa: F401  (ensure Dash is importable first)

try:
    from ._imports_ import *  # noqa: F403
    from ._imports_ import __all__ as _generated_all
except ImportError as _err:  # pragma: no cover - only without a build
    raise ImportError(
        "dash_deckgl_map has not been built. Run `npm install && npm run build` "
        "in the repository, or install a released wheel."
    ) from _err

from . import layer_ops
from .builders import (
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
from .colormaps import COLORMAPS, colormap_stops
from .data_server import DataServer

_basepath = _os.path.dirname(_os.path.abspath(__file__))
with open(_os.path.join(_basepath, "package-info.json")) as _f:
    _package = _json.load(_f)

package_name = _package["name"].replace(" ", "_").replace("-", "_")
__version__ = _package["version"]

_main_bundle = f"{package_name}.min.js"

_js_dist = [
    {"relative_package_path": _main_bundle, "namespace": package_name},
    {
        "relative_package_path": _main_bundle + ".map",
        "namespace": package_name,
        "dynamic": True,
    },
]

# Files the bundle loads at runtime rather than via <script> tags: the
# deck.gl-raster decoder Web Worker chunk (named by webpack chunk id), its
# source map, and the LERC codec's .wasm. Dash only serves registered files,
# so register whatever the build emitted.
_mimetypes.add_type("application/wasm", ".wasm")
_js_dist.extend(
    {"relative_package_path": _name, "namespace": package_name, "dynamic": True}
    for _name in sorted(_os.listdir(_basepath))
    if _name not in (_main_bundle, _main_bundle + ".map", "proptypes.js")
    and _name.endswith((".js", ".js.map", ".wasm"))
)

# Runtime prop validation generated from the TypeScript types; loaded only
# in debug mode.
_js_dist.append({"dev_package_path": "proptypes.js", "dev_only": True, "namespace": package_name})

_css_dist: list = []

for _component in _generated_all:
    locals()[_component]._js_dist = _js_dist
    locals()[_component]._css_dist = _css_dist

__all__ = [
    *_generated_all,
    "COLORMAPS",
    "CogLayer",
    "DataServer",
    "GeoArrowPathLayer",
    "GeoArrowPolygonLayer",
    "GeoArrowScatterLayer",
    "GeoArrowSolidPolygonLayer",
    "GeoJsonLayer",
    "MosaicLayer",
    "MultiCogLayer",
    "MvtLayer",
    "RasterStyle",
    "ScatterLayer",
    "XyzRasterLayer",
    "colormap_stops",
    "layer_ops",
]
