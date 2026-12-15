# Common tasks. Python commands run through uv; JS through npm.
#
#   make install          npm + Python dependencies, Playwright's Chromium
#   make build            JS bundle + generated Python component
#   make test             JS unit + Python unit + UI tests (no screenshots)
#   make test-ui-docker   full UI suite incl. screenshot baselines, in Docker
#   make update-baselines regenerate screenshot baselines (in Docker)

PLAYWRIGHT_VERSION := 1.66.0
IMAGE := mcr.microsoft.com/playwright/python:v$(PLAYWRIGHT_VERSION)-noble
UV_VERSION := 0.9.22

# Runs pytest (args in $(2)) inside the pinned Playwright image as the current user,
# with the repo mounted. The JS bundle must be built on the host first.
DOCKER_RUN = docker run --rm --ipc=host \
	--user $$(id -u):$$(id -g) \
	-v $(CURDIR):/work -w /work \
	-e HOME=/tmp -e UV_PROJECT_ENVIRONMENT=/tmp/venv -e UV_CACHE_DIR=/tmp/uv-cache \
	-e DECKMAP_SCREENSHOTS=1 $(1) \
	$(IMAGE) bash -c "pip install --quiet --user uv==$(UV_VERSION) \
		&& /tmp/.local/bin/uv sync --frozen --no-group fixtures --quiet \
		&& /tmp/.local/bin/uv run --no-sync pytest $(2)"

.PHONY: install build build-js build-py test test-js test-py test-ui lint format \
	test-ui-docker update-baselines fixtures colormaps clean

install:
	npm ci
	uv sync
	uv run playwright install chromium

build: build-js build-py

build-js:
	npm run build:js

build-py:
	uv run npm run build:backends

test: test-js test-py test-ui

test-js:
	npm test

test-py:
	uv run pytest tests/unit_py -q

test-ui:
	uv run pytest tests/ui -q

lint:
	npm run typecheck
	npm run lint
	uv run ruff check .
	uv run ruff format --check .

format:
	npm run format
	uv run ruff format .
	uv run ruff check --fix .

test-ui-docker: build
	$(call DOCKER_RUN,,tests/ui -q)

update-baselines: build
	$(call DOCKER_RUN,-e DECKMAP_UPDATE_BASELINES=1,tests/ui/test_screenshots.py -q)

fixtures:
	uv run python scripts/make_fixtures.py

colormaps:
	uv run python scripts/make_colormaps.py

clean:
	rm -rf dash_deckgl_map/*.js dash_deckgl_map/*.js.map dash_deckgl_map/*.wasm \
		dash_deckgl_map/*.LICENSE.txt dash_deckgl_map/DeckMap.py dash_deckgl_map/_imports_.py \
		dash_deckgl_map/metadata.json dash_deckgl_map/package-info.json dist
