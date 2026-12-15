"""Helpers shared by the UI tests."""

from __future__ import annotations

import io
import json
from dataclasses import dataclass, field

from PIL import Image
from playwright.sync_api import Page

FIXTURE_BOUNDS = [10.0, 45.0, 11.0, 46.0]
MAP_STYLE = {"width": "600px", "height": "500px"}
DEFAULT_TIMEOUT_MS = 20_000


@dataclass
class Request:
    url: str
    method: str
    body: str | None = None
    response_body: bytes | None = None


@dataclass
class Traffic:
    """Every request the page makes, split into Dash callbacks and data."""

    page: Page
    requests: list[Request] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.page.on("requestfinished", self._on_finished)

    def _on_finished(self, request) -> None:
        entry = Request(url=request.url, method=request.method, body=request.post_data)
        if "_dash-update-component" in request.url:
            resp = request.response()
            entry.response_body = resp.body() if resp else None
        self.requests.append(entry)

    def mark(self) -> int:
        """Position to compare against later (``since``)."""
        return len(self.requests)

    def since(self, mark: int) -> list[Request]:
        return self.requests[mark:]

    def callbacks(self, mark: int = 0) -> list[Request]:
        return [r for r in self.since(mark) if "_dash-update-component" in r.url]

    def data(self, mark: int = 0, contains: str = "/fixtures/") -> list[Request]:
        return [r for r in self.since(mark) if contains in r.url]


class MapDriver:
    """Reads a DeckMap's state through window.__dashDeckMaps[map_id]."""

    def __init__(self, page: Page, map_id: str, traffic: Traffic, errors: list[str]):
        self.page = page
        self.map_id = map_id
        self.traffic = traffic
        self.page_errors = errors

    # -- state ---------------------------------------------------------------
    def _api(self, expr: str, *args):
        return self.page.evaluate(
            f"([id, args]) => {{ const m = window.__dashDeckMaps[id]; return {expr}; }}",
            [self.map_id, list(args)],
        )

    def status(self) -> dict:
        return self._api("m.status()")

    def layer_ids(self) -> list[str]:
        return self._api("m.layerIds()")

    def layer_props(self, layer_id: str) -> dict | None:
        return self._api("m.layerProps(args[0])", layer_id)

    def source_creations(self) -> dict:
        return self._api("m.sourceCreations()")

    def view_state(self) -> dict:
        return self._api("m.viewState()")

    def project(self, lon: float, lat: float) -> tuple[float, float]:
        xy = self._api("m.project(args[0], args[1])", lon, lat)
        assert xy is not None, "map has no viewport yet"
        return xy[0], xy[1]

    # -- waiting -------------------------------------------------------------
    def wait_mounted(self) -> None:
        self.page.wait_for_function(
            "id => window.__dashDeckMaps && window.__dashDeckMaps[id] "
            "&& window.__dashDeckMaps[id].drawn()",
            arg=self.map_id,
            timeout=DEFAULT_TIMEOUT_MS,
        )

    def wait_status(self, layer_id: str, state: str = "ready", timeout: int = DEFAULT_TIMEOUT_MS):
        """Wait until ``layer_id`` reaches ``state``; fail fast on 'error'."""
        handle = self.page.wait_for_function(
            """([id, layer, state]) => {
                const s = window.__dashDeckMaps[id].status()[layer];
                if (s && s.state === 'error' && state !== 'error') return {error: s};
                return s && s.state === state ? {ok: s} : null;
            }""",
            arg=[self.map_id, layer_id, state],
            timeout=timeout,
        )
        result = handle.json_value()
        assert "error" not in result, f"layer {layer_id!r} failed: {result['error']}"
        return result["ok"]

    def wait_idle(self, quiet_ms: int = 400, timeout: int = DEFAULT_TIMEOUT_MS) -> None:
        """Wait until every layer and tile is loaded and deck.gl stopped drawing.

        The quiet period matters for interaction tests: software WebGL keeps
        the main thread busy while frames are drawn, which can stretch a
        click past the gesture recognizer's tap threshold.
        """
        self.page.wait_for_function(
            "([id, quiet]) => { const m = window.__dashDeckMaps[id]; "
            "return m.allLoaded() && m.msSinceLastDraw() > quiet; }",
            arg=[self.map_id, quiet_ms],
            timeout=timeout,
            polling=100,
        )

    def wait_layers(self, ids: list[str], timeout: int = DEFAULT_TIMEOUT_MS) -> None:
        self.page.wait_for_function(
            "([id, ids]) => JSON.stringify(window.__dashDeckMaps[id].layerIds()) "
            "=== JSON.stringify(ids)",
            arg=[self.map_id, ids],
            timeout=timeout,
        )

    # -- pixels --------------------------------------------------------------
    def screenshot(self) -> Image.Image:
        png = self.page.locator(f"#{self.map_id}").screenshot()
        return Image.open(io.BytesIO(png)).convert("RGBA")

    def pixel_at(self, lon: float, lat: float, image: Image.Image | None = None):
        """RGB of the rendered map at a geographic position."""
        img = image or self.screenshot()
        x, y = self.project(lon, lat)
        r, g, b, _ = img.getpixel((round(x), round(y)))
        return (r, g, b)

    # -- interaction -----------------------------------------------------------
    def click_at(self, lon: float, lat: float) -> None:
        x, y = self.project(lon, lat)
        self.page.locator(f"#{self.map_id}").click(position={"x": x, "y": y})

    def hover_at(self, lon: float, lat: float) -> None:
        x, y = self.project(lon, lat)
        self.page.locator(f"#{self.map_id}").hover(position={"x": x, "y": y})


def close(rgb, expected, tol: int = 40) -> bool:
    return all(abs(a - b) <= tol for a, b in zip(rgb, expected, strict=True))


def assert_color(rgb, expected, tol: int = 40, where: str = "") -> None:
    assert close(rgb, expected, tol), f"pixel {where} is {rgb}, expected ~{expected}"


def payload_size(req: Request) -> int:
    return len(req.response_body or b"")


def callback_outputs(req: Request) -> list[str]:
    body = json.loads(req.body or "{}")
    return [body.get("output", "")]


def map_app(make_app, layers, *, extra=(), events=("layerStatus",), **map_kwargs):
    """A Dash app with one DeckMap fitted to the fixture area, plus ``extra``."""
    from dash import html

    from dash_deckgl_map import DeckMap, layer_ops

    app = make_app()
    props = {
        "fitBounds": FIXTURE_BOUNDS,
        "fitBoundsOptions": {"padding": 0},
        "enableEvents": list(events),
        "style": MAP_STYLE,
        **map_kwargs,
    }
    app.layout = html.Div([DeckMap(id="map", layers=layer_ops.to_dict(layers), **props), *extra])
    return app
