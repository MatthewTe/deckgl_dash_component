"""Serve in-memory data to DeckMap layers by URL instead of through callbacks.

Returning a large GeoJSON from a callback sends it to the browser as part of
the callback's JSON response, and again whenever the prop is re-sent. With a
``DataServer``, the callback returns only a URL; the browser fetches the data
directly (and caches it), and an update of the data produces a new URL so the
layer reloads::

    server = DataServer(app)

    @callback(Output("map", "layers"), Input("run", "n_clicks"))
    def run(_):
        gdf = compute()                                  # e.g. a GeoDataFrame
        url = server.register("result", gdf)             # small string
        return layer_ops.add(GeoJsonLayer(id="result", url=url))

Storage is in-process memory by default. With several worker processes
(gunicorn -w N) a browser request may reach a different process than the one
that registered the data: pass a shared ``store`` (any MutableMapping, e.g.
backed by Redis or a disk cache) in that case.
"""

from __future__ import annotations

import hashlib
import json
import threading
from collections.abc import MutableMapping
from typing import Any

import flask

__all__ = ["DataServer"]


class DataServer:
    """Register data under a key and get back a URL the browser can fetch.

    Args:
        app: The ``dash.Dash`` app (its Flask server gets one route).
        route: URL prefix of the route. Default ``/_deckmap-data/``.
        store: Mapping used to hold serialized payloads. Default: an
            in-memory dict (per process).
        max_age: ``Cache-Control`` max-age in seconds. URLs change whenever
            data changes, so long caching is safe. Default one day.
    """

    def __init__(
        self,
        app: Any,
        route: str = "/_deckmap-data/",
        store: MutableMapping[str, bytes] | None = None,
        max_age: int = 86400,
    ) -> None:
        if not route.startswith("/") or not route.endswith("/"):
            raise ValueError("route must start and end with '/'")
        self._store: MutableMapping[str, bytes] = store if store is not None else {}
        self._lock = threading.Lock()
        self._route = route
        self._max_age = max_age
        server: flask.Flask = app.server
        # Respect the app's url prefix (requests_pathname_prefix), e.g. when
        # deployed behind a path like /apps/my-app/.
        self._prefix = (app.config.get("requests_pathname_prefix") or "/").rstrip("/")
        endpoint = "dash_deckgl_map_data_" + hashlib.sha1(route.encode()).hexdigest()[:8]
        server.add_url_rule(route.rstrip("/") + "/<key>", endpoint=endpoint, view_func=self._serve)

    def register(self, key: str, data: Any) -> str:
        """Store ``data`` as GeoJSON/JSON under ``key``; return its URL.

        ``data`` may be a dict/list, a JSON string or bytes, or any object with
        ``__geo_interface__`` (GeoDataFrame, shapely geometry). Registering a
        key again replaces its data and returns a new URL (the version
        changes), which makes layers reload.
        """
        if not key or "/" in key or "?" in key:
            raise ValueError(f"invalid key {key!r}")
        payload = self._serialize(data)
        version = hashlib.sha1(payload).hexdigest()[:12]
        with self._lock:
            self._store[key] = payload
        return f"{self._prefix}{self._route}{key}?v={version}"

    def unregister(self, key: str) -> None:
        """Drop ``key`` (its URL then returns 404)."""
        with self._lock:
            self._store.pop(key, None)

    def __contains__(self, key: str) -> bool:
        return key in self._store

    @staticmethod
    def _serialize(data: Any) -> bytes:
        if isinstance(data, bytes):
            return data
        if isinstance(data, str):
            return data.encode()
        if hasattr(data, "to_json") and hasattr(data, "__geo_interface__"):
            # GeoDataFrame: its own encoder handles numpy types and dates.
            return data.to_json().encode()
        if hasattr(data, "__geo_interface__"):
            data = data.__geo_interface__
        return json.dumps(data, separators=(",", ":")).encode()

    def _serve(self, key: str) -> flask.Response:
        payload = self._store.get(key)
        if payload is None:
            flask.abort(404)
        etag = hashlib.sha1(payload).hexdigest()
        if flask.request.if_none_match.contains(etag):
            return flask.Response(status=304)
        resp = flask.Response(payload, mimetype="application/json")
        resp.set_etag(etag)
        resp.headers["Cache-Control"] = f"public, max-age={self._max_age}"
        return resp
