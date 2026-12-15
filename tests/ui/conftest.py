"""UI test harness: real Dash apps driven by Playwright (headless Chromium).

- Fixture data (COGs, GeoJSON, MVT, PNG tiles) is served by the app itself
  from tests/fixtures, so tests never touch the network. Flask's send_file
  supports HTTP range requests, which COG reading relies on.
- WebGL runs on SwiftShader (software GL), so the suite needs no GPU.
- Each test builds its own Dash app with ``make_app`` and serves it with
  ``serve``; the ``map_driver`` helpers read state from the component's
  ``window.__dashDeckMaps`` debug hook.
"""

from __future__ import annotations

import os
import threading
from collections.abc import Callable, Iterator
from pathlib import Path

import dash
import flask
import pytest
from werkzeug.serving import make_server

from .helpers import MapDriver, Traffic

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"

# Screenshot baselines are only valid in the pinned Playwright Docker image;
# see tests/ui/test_screenshots.py and `make test-ui-docker`.
IN_DOCKER_IMAGE = os.environ.get("DECKMAP_SCREENSHOTS") == "1"


@pytest.fixture(scope="session")
def browser_type_launch_args(browser_type_launch_args):
    return {
        **browser_type_launch_args,
        "args": [
            "--use-angle=swiftshader",
            "--enable-unsafe-swiftshader",
            "--ignore-gpu-blocklist",
        ],
    }


@pytest.fixture(scope="session")
def browser_context_args(browser_context_args):
    return {**browser_context_args, "viewport": {"width": 900, "height": 700}}


def add_fixture_routes(server: flask.Flask) -> None:
    """Serve tests/fixtures under /fixtures/ plus synthetic XYZ tile routes."""

    @server.route("/fixtures/<path:path>")
    def fixture_file(path):
        full = FIXTURES / path
        if not full.is_file():
            if path.startswith("mvt/") and path.endswith(".pbf"):
                # Tiles outside the fixture area: an empty tile, not a 404.
                return flask.Response(b"", mimetype="application/x-protobuf")
            flask.abort(404)
        return flask.send_file(full, conditional=True, max_age=0)

    @server.route("/tiles/basemap/<int:z>/<int:x>/<int:y>.png")
    def basemap_tile(z, x, y):
        return flask.send_file(FIXTURES / "tiles" / "basemap.png", max_age=0)

    @server.route("/tiles/xyz/<int:z>/<int:x>/<int:y>.png")
    def xyz_tile(z, x, y):
        name = "xyz_even.png" if (x + y) % 2 == 0 else "xyz_odd.png"
        return flask.send_file(FIXTURES / "tiles" / name, max_age=0)


@pytest.fixture
def make_app() -> Callable[..., dash.Dash]:
    """Create a Dash app with the fixture routes registered."""

    def _make(**kwargs) -> dash.Dash:
        app = dash.Dash(__name__, **kwargs)
        add_fixture_routes(app.server)
        return app

    return _make


@pytest.fixture
def serve() -> Iterator[Callable[[dash.Dash], str]]:
    """Run a Dash app in a background thread; returns its base URL."""
    servers = []

    def _serve(app: dash.Dash) -> str:
        srv = make_server("127.0.0.1", 0, app.server, threaded=True)
        thread = threading.Thread(target=srv.serve_forever, daemon=True)
        thread.start()
        servers.append(srv)
        return f"http://127.0.0.1:{srv.server_port}"

    yield _serve
    for srv in servers:
        srv.shutdown()


@pytest.fixture
def traffic(page) -> Traffic:
    """Records Dash callback requests and fixture/tile requests."""
    return Traffic(page)


@pytest.fixture
def open_map(page, serve, traffic) -> Callable[..., MapDriver]:
    """Serve ``app``, open it, and return a driver for map ``map_id``."""
    errors: list[str] = []
    page.on("pageerror", lambda exc: errors.append(str(exc)))

    def _open(app: dash.Dash, map_id: str = "map") -> MapDriver:
        url = serve(app)
        page.goto(url)
        driver = MapDriver(page, map_id, traffic, errors)
        driver.wait_mounted()
        return driver

    return _open
