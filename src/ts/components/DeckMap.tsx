/**
 * DeckMap: the React component behind `dash_deckgl_map.DeckMap`.
 *
 * The `Props` type below IS the Python API: dash-generate-components reads
 * it (and the comment above each prop) to write dash_deckgl_map/DeckMap.py.
 * Treat it as a versioned interface and record changes in CHANGELOG.md.
 *
 * Design goals (see docs/ARCHITECTURE.md):
 *   - Heavy data never crosses Dash: specs carry URLs, the browser fetches.
 *   - Layers are a dict keyed by id, so a `dash.Patch` can add, change or
 *     delete one layer by id; draw order is a separate small list.
 *   - Changing a layer's style never reloads its data (see ../cache.ts).
 *   - Events are opt-in, rate-limited and plain JSON.
 *   - The camera never waits on a Python round-trip.
 */
import React, {useCallback, useEffect, useMemo, useRef, useState} from 'react';
import DeckGL from '@deck.gl/react';
import {FlyToInterpolator, WebMercatorViewport} from '@deck.gl/core';
import type {Layer, PickingInfo} from '@deck.gl/core';

import {reconcile} from '../cache';
import type {CacheEntry} from '../cache';
import {BASEMAP_LAYER_ID, buildBasemap, resolveBasemap} from '../basemap';
import {cleanViewState, createThrottle, rootLayer, sameJSON, sanitizePick} from '../events';
import {REGISTRY} from '../layers/registry';
import {commonProps} from '../layers/common';
import {StatusTracker} from '../status';
import {registerDebugApi, summarizeLayer} from '../testHook';
import type {BaseLayerSpec, Bounds, BuildContext, PickPayload} from '../types';

type EventName = 'click' | 'hover' | 'viewState' | 'layerStatus';

const CAMERA_KEYS = ['longitude', 'latitude', 'zoom', 'pitch', 'bearing'];

function cameraOf(vs: Record<string, unknown>): Record<string, unknown> {
    const out: Record<string, unknown> = {};
    for (const k of CAMERA_KEYS) {
        if (vs[k] !== undefined) {
            out[k] = vs[k];
        }
    }
    return out;
}

type ViewState = {
    longitude: number;
    latitude: number;
    zoom: number;
    pitch?: number;
    bearing?: number;
    /** Milliseconds; when set from Python the camera flies there. */
    transitionDuration?: number;
};

type FitBoundsOptions = {
    /** Padding in pixels around the bounds. Default 20. */
    padding?: number;
    /** Never zoom in further than this. */
    maxZoom?: number;
    /** Fly-to duration in milliseconds. Default 0 (jump). */
    duration?: number;
};

type Props = {
    /**
     * The ID used to identify this component in Dash callbacks.
     */
    id?: string;

    /**
     * Layers keyed by layer id: `{id: spec}`. Each spec is a dict with a
     * `type` ('cog', 'multi-cog', 'mosaic', 'geojson', 'mvt', 'scatter',
     * 'xyz-raster') and that type's fields; build them with the helpers in
     * `dash_deckgl_map` (e.g. `CogLayer(...)`). See docs/LAYERS.md.
     *
     * Update layers with `dash.Patch` (or the `dash_deckgl_map.layer_ops`
     * helpers) so only the change is sent: `p["dem"]["opacity"] = 0.5`.
     * A layer's data is reloaded only when its source fields (url, urls,
     * items, data) change; any other change is applied in place.
     * Layer ids should not be integer-like strings ('1', '2'): JavaScript
     * orders those keys first, which would change the default draw order.
     */
    layers?: Record<string, object>;

    /**
     * Draw order, bottom first, as a list of layer ids. Optional: layers not
     * listed are drawn above the listed ones, in insertion order, and ids
     * that no longer exist are ignored. So adding or removing layers never
     * requires updating this list; set it only to reorder.
     */
    layerOrder?: string[];

    /**
     * Basemap under the layers: a preset ('osm', 'esri-imagery') or an XYZ
     * tile URL template ('https://.../{z}/{x}/{y}.png'). None (default)
     * draws no basemap. Note OSM's tile usage policy before using 'osm' in
     * production.
     */
    basemap?: string | null;

    /**
     * Attribution text for the basemap. Defaults to the preset's
     * attribution; set it when `basemap` is a custom URL.
     */
    basemapAttribution?: string | null;

    /**
     * Camera used on first render: {longitude, latitude, zoom, pitch,
     * bearing}.
     */
    initialViewState?: ViewState;

    /**
     * Current camera. Set it from Python to move the map (add
     * `transitionDuration` in ms to fly there). When 'viewState' is in
     * `enableEvents`, the component writes it back once the user stops
     * moving the map (debounced), never on every frame.
     */
    viewState?: ViewState;

    /**
     * Fit the camera to [west, south, east, north]. Applied whenever it is
     * set; the component then resets it to None so the same bounds can be
     * sent again.
     */
    fitBounds?: number[] | null;

    /**
     * Options for `fitBounds` and per-layer `zoomToSource`:
     * {padding, maxZoom, duration}.
     */
    fitBoundsOptions?: FitBoundsOptions;

    /**
     * Events reported back to Dash; nothing is sent unless listed here.
     * Any of 'click' (clickInfo), 'hover' (hoverInfo, throttled),
     * 'viewState' (debounced) and 'layerStatus'.
     */
    enableEvents?: EventName[];

    /**
     * Minimum ms between `hoverInfo` updates.
     */
    hoverThrottleMs?: number;

    /**
     * Quiet period in ms before a camera change is reported as `viewState`.
     */
    viewStateDebounceMs?: number;

    /**
     * Last click: {layerId, coordinate: [lon, lat], pixel: [x, y],
     * sourceLayerId?, tile?, ...type-specific fields (e.g. `properties` for
     * vector features)}. Read-only: written by the component.
     */
    clickInfo?: Record<string, unknown> | null;

    /**
     * Current hover, same shape as `clickInfo`, or None. Read-only.
     */
    hoverInfo?: Record<string, unknown> | null;

    /**
     * Load status per layer id: {id: {state: 'loading' | 'ready' |
     * 'error', message?, tileErrors?}}. A failed layer never breaks the
     * others. Written by the component when 'layerStatus' is in
     * `enableEvents`. Read-only.
     */
    layerStatus?: Record<string, object>;

    /**
     * Enable map interaction (pan, zoom, rotate). Default True.
     */
    controller?: boolean;

    /**
     * Show the attribution box (basemap and layer `attribution` fields).
     * Default True.
     */
    showAttribution?: boolean;

    /**
     * CSS for the map container. Defaults to 100% width, 500px height.
     */
    style?: object;

    /**
     * CSS class of the map container.
     */
    className?: string;

    /**
     * Dash-assigned callback that reports property changes to Dash.
     */
    setProps?: (props: Record<string, unknown>) => void;
};

/**
 * A deck.gl map for Dash. Layers are small JSON specs keyed by id; raster
 * data (Cloud-Optimized GeoTIFFs) is read and rendered in the browser with
 * deck.gl-raster, so only layer descriptions ever cross the Dash boundary.
 * Events are opt-in, rate-limited and plain JSON.
 */
const DeckMap = ({
    id,
    layers,
    layerOrder,
    basemap = null,
    basemapAttribution = null,
    initialViewState = {longitude: 0, latitude: 0, zoom: 1, pitch: 0, bearing: 0},
    viewState: viewStateProp,
    fitBounds,
    fitBoundsOptions,
    enableEvents = [],
    hoverThrottleMs = 100,
    viewStateDebounceMs = 250,
    controller = true,
    showAttribution = true,
    style,
    className,
    setProps,
}: Props) => {
    // ------------------------------------------------------------------
    // "Live" ref: latest props for handlers that are created once, so
    // <DeckGL> never sees new handler identities and nothing goes stale.
    // ------------------------------------------------------------------
    const live = useRef({
        setProps,
        enableEvents,
        hoverThrottleMs,
        viewStateDebounceMs,
        fitBoundsOptions,
        layers,
    });
    live.current = {
        setProps,
        enableEvents,
        hoverThrottleMs,
        viewStateDebounceMs,
        fitBoundsOptions,
        layers,
    };
    const has = (evt: EventName) => (live.current.enableEvents || []).includes(evt);

    const container = useRef<HTMLDivElement | null>(null);
    const deckRef = useRef<{deck?: unknown} | null>(null);

    // ------------------------------------------------------------------
    // Camera: owned locally. deck.gl emits ~60 updates/s while dragging;
    // Dash only gets a debounced summary.
    // ------------------------------------------------------------------
    const [viewState, setViewState] = useState<Record<string, unknown>>(
        () => (viewStateProp || initialViewState) as Record<string, unknown>
    );
    const viewStateRef = useRef(viewState);
    viewStateRef.current = viewState;
    const lastReported = useRef<unknown>(null);
    const vsTimer = useRef<ReturnType<typeof setTimeout> | null>(null);

    const reportViewState = useCallback((vs: Record<string, unknown>) => {
        if (!has('viewState') || !live.current.setProps) {
            return;
        }
        if (vsTimer.current) {
            clearTimeout(vsTimer.current);
        }
        vsTimer.current = setTimeout(() => {
            const clean = cleanViewState(vs);
            if (!sameJSON(clean, lastReported.current)) {
                lastReported.current = clean;
                live.current.setProps?.({viewState: clean});
            }
        }, live.current.viewStateDebounceMs);
    }, []);

    // The camera last set programmatically (fitBounds, viewState prop,
    // zoomToSource). deck.gl's controller can report a non-interactive,
    // stale camera while it initializes (its first viewport size is a
    // placeholder); such a report must not undo a programmatic move.
    const programmatic = useRef<Record<string, unknown> | null>(null);

    const onViewStateChange = useCallback(
        ({
            viewState: vs,
            interactionState,
        }: {
            viewState: Record<string, unknown>;
            interactionState?: Record<string, unknown>;
        }) => {
            const interactive = interactionState && Object.values(interactionState).some(Boolean);
            const target = programmatic.current;
            if (interactive) {
                programmatic.current = null;
            } else if (
                target &&
                interactionState &&
                !sameJSON(cleanViewState(vs), cleanViewState(target))
            ) {
                // Keep the programmatic camera; accept the rest (e.g. size).
                vs = {...vs, ...cameraOf(target)};
            }
            setViewState(vs);
            reportViewState(vs);
        },
        [reportViewState]
    );

    /** Move the camera from code (not the user). */
    const setCamera = useCallback(
        (vs: Record<string, unknown>) => {
            programmatic.current = vs;
            onViewStateChange({viewState: vs});
        },
        [onViewStateChange]
    );

    // Python -> camera, with the echo guard: when we report a viewState,
    // Dash writes it back into the prop; that echo must not snap the camera.
    useEffect(() => {
        if (!viewStateProp || sameJSON(viewStateProp, lastReported.current)) {
            return;
        }
        const {transitionDuration, ...rest} = viewStateProp;
        programmatic.current = {...viewStateRef.current, ...rest};
        setViewState((prev) => ({
            ...prev,
            ...rest,
            ...(transitionDuration
                ? {transitionDuration, transitionInterpolator: new FlyToInterpolator()}
                : {transitionDuration: 0}),
        }));
    }, [viewStateProp]);

    const flyToBounds = useCallback(
        (bounds: Bounds) => {
            const el = container.current;
            const opts = live.current.fitBoundsOptions || {};
            const [west, south, east, north] = bounds;
            const fit = new WebMercatorViewport({
                width: (el && el.clientWidth) || 800,
                height: (el && el.clientHeight) || 500,
            }).fitBounds(
                [
                    [west, south],
                    [east, north],
                ],
                {padding: opts.padding ?? 20, maxZoom: opts.maxZoom}
            );
            const duration = opts.duration ?? 0;
            setCamera({
                ...viewStateRef.current,
                longitude: fit.longitude,
                latitude: fit.latitude,
                zoom: fit.zoom,
                ...(duration
                    ? {
                          transitionDuration: duration,
                          transitionInterpolator: new FlyToInterpolator(),
                      }
                    : {transitionDuration: 0}),
            });
        },
        [setCamera]
    );

    // Layers that asked to be rebuilt (same source) after async metadata
    // arrived; `rebuildTick` re-runs the layer memo.
    const [rebuildTick, setRebuildTick] = useState(0);
    const forced = useRef<Set<string> | 'all'>(new Set());
    const requestRebuild = useCallback((layerId: string | 'all') => {
        if (layerId === 'all') {
            forced.current = 'all';
        } else if (forced.current !== 'all') {
            forced.current.add(layerId);
        }
        setRebuildTick((t) => t + 1);
    }, []);
    const getDevice = useCallback(() => {
        const deck = deckRef.current && (deckRef.current.deck as {device?: unknown} | undefined);
        return (deck && deck.device) as import('@luma.gl/core').Device | undefined;
    }, []);

    // fitBounds: apply, then clear so the same value can be sent again.
    // Before deck.gl has loaded, the canvas size is unknown and deck reports
    // its own initial camera, so the fit waits for onLoad.
    const deckLoaded = useRef(false);
    const pendingFit = useRef<Bounds | null>(null);
    useEffect(() => {
        if (!fitBounds || fitBounds.length !== 4) {
            return;
        }
        if (deckLoaded.current) {
            flyToBounds(fitBounds as Bounds);
        } else {
            pendingFit.current = fitBounds as Bounds;
        }
        live.current.setProps?.({fitBounds: null});
    }, [JSON.stringify(fitBounds)]);

    const onLoad = useCallback(() => {
        deckLoaded.current = true;
        // Layers built before the GPU device existed (e.g. colormaps for
        // multi-cog) are rebuilt once with it; sources are kept.
        requestRebuild('all');
        if (pendingFit.current) {
            const bounds = pendingFit.current;
            pendingFit.current = null;
            flyToBounds(bounds);
        }
    }, [flyToBounds, requestRebuild]);

    // ------------------------------------------------------------------
    // Status: per-layer load state, coalesced, written only when enabled.
    // ------------------------------------------------------------------
    const tracker = useMemo(
        () =>
            new StatusTracker((s) => {
                if (has('layerStatus')) {
                    live.current.setProps?.({layerStatus: s});
                }
            }),
        []
    );
    useEffect(() => () => tracker.dispose(), [tracker]);

    // zoomToSource: fly to a layer's bounds once per source.
    const zoomedSources = useRef(new Set<string>());
    const cache = useRef(new Map<string, CacheEntry<Layer>>());
    const sourceCreations = useRef<Record<string, number>>({});
    const buildCount = useRef(0);

    const makeContext = useCallback(
        (layerId: string): BuildContext => ({
            rebuild: () => requestRebuild(layerId),
            getDevice,
            setStatus: (state, message) => tracker.set(layerId, state, message),
            tileError: (err) => {
                console.warn(`DeckMap: tile failed in layer "${layerId}"`, err);
                tracker.tileError(layerId);
            },
            setBounds: (bounds) => {
                const spec = (live.current.layers as Record<string, BaseLayerSpec> | undefined)?.[
                    layerId
                ];
                const entry = cache.current.get(layerId);
                const key = `${layerId}|${entry ? entry.srcKey : ''}`;
                if (spec && spec.zoomToSource && !zoomedSources.current.has(key)) {
                    zoomedSources.current.add(key);
                    flyToBounds(bounds);
                }
            },
        }),
        [tracker, flyToBounds, requestRebuild, getDevice]
    );

    // ------------------------------------------------------------------
    // Layers: JSON specs -> deck.gl layers through the per-id cache.
    // ------------------------------------------------------------------
    const basemapInfo = resolveBasemap(basemap, basemapAttribution);
    const basemapLayer = useMemo(
        () => (basemapInfo ? buildBasemap(basemapInfo.url) : null),
        [basemapInfo && basemapInfo.url]
    );

    const {deckLayers, attributions} = useMemo(() => {
        buildCount.current += 1;
        const result = reconcile<Layer>(
            cache.current,
            layers as Record<string, BaseLayerSpec> | undefined,
            layerOrder,
            {
                registry: REGISTRY,
                build: (layerId, spec, type, source) =>
                    type.build(spec, source, commonProps(layerId, spec), makeContext(layerId)),
                force: forced.current,
            }
        );
        forced.current = new Set();
        cache.current = result.cache;
        tracker.remove(result.removed);

        const out: Layer[] = [];
        const attrib: string[] = [];
        for (const layerId of result.ids) {
            const entry = result.cache.get(layerId) as CacheEntry<Layer>;
            const spec = (layers as Record<string, BaseLayerSpec>)[layerId];
            if (entry.error) {
                if (entry.rebuilt) {
                    console.error(`DeckMap: layer "${layerId}": ${entry.error}`);
                    tracker.reset(layerId, 'error', entry.error);
                }
                continue;
            }
            if (entry.newSource) {
                sourceCreations.current[layerId] = (sourceCreations.current[layerId] || 0) + 1;
                const type = REGISTRY[spec.type];
                const ready = type.readyOnBuild ? type.readyOnBuild(spec) : false;
                tracker.reset(layerId, ready ? 'ready' : 'loading');
            } else if (entry.rebuilt && tracker.get(layerId)?.state === 'error') {
                // Same source that failed before: keep the error.
            }
            if (entry.layer) {
                out.push(entry.layer);
            }
            if (spec.attribution && spec.visible !== false) {
                attrib.push(spec.attribution);
            }
        }
        for (const removedId of result.removed) {
            delete sourceCreations.current[removedId];
        }
        return {deckLayers: out, attributions: attrib};
    }, [layers, layerOrder, makeContext, tracker, rebuildTick]);

    const allLayers = useMemo(
        () => (basemapLayer ? [basemapLayer, ...deckLayers] : deckLayers),
        [basemapLayer, deckLayers]
    );

    // Runtime errors (failed source open, data fetch, shader) arrive here
    // with the (sub)layer that raised them; map back to the Python id.
    const onError = useCallback(
        (error: Error, layer?: Layer | null) => {
            const root = rootLayer(layer);
            const layerId = root ? root.id : null;
            console.error(`DeckMap: layer "${layerId}" failed:`, error);
            if (layerId && layerId !== BASEMAP_LAYER_ID) {
                tracker.set(
                    layerId,
                    'error',
                    error && error.message ? error.message : String(error)
                );
            }
        },
        [tracker]
    );

    // ------------------------------------------------------------------
    // Events -> Dash (opt-in, sanitized, rate-limited).
    // ------------------------------------------------------------------
    const enrichPick = (info: PickingInfo | null): PickPayload | null => {
        const payload = sanitizePick(info);
        if (!payload || !payload.layerId) {
            return payload;
        }
        const spec = (live.current.layers as Record<string, BaseLayerSpec> | undefined)?.[
            payload.layerId
        ];
        const type = spec && REGISTRY[spec.type];
        if (type && type.sanitizePick && info) {
            Object.assign(payload, type.sanitizePick(info, spec as BaseLayerSpec));
        }
        return payload;
    };

    const hoverThrottle = useMemo(
        () =>
            createThrottle<PickPayload | null>(
                (payload) => live.current.setProps?.({hoverInfo: payload}),
                () => live.current.hoverThrottleMs,
                (p) => (p ? `${p.layerId}|${p.coordinate.map((c) => c.toFixed(5))}` : null)
            ),
        []
    );

    useEffect(
        () => () => {
            hoverThrottle.cancel();
            if (vsTimer.current) {
                clearTimeout(vsTimer.current);
            }
        },
        [hoverThrottle]
    );

    const onHover = useCallback(
        (info: PickingInfo) => {
            if (!has('hover') || !live.current.setProps) {
                return;
            }
            hoverThrottle(enrichPick(info && info.picked ? info : null));
        },
        [hoverThrottle]
    );

    const onClick = useCallback((info: PickingInfo) => {
        if (has('click') && live.current.setProps) {
            live.current.setProps({clickInfo: enrichPick(info)});
        }
    }, []);

    const hoverEnabled = enableEvents.includes('hover');
    const clickEnabled = enableEvents.includes('click');
    const getCursor = useCallback(
        ({isDragging, isHovering}: {isDragging: boolean; isHovering: boolean}) =>
            isDragging ? 'grabbing' : isHovering && has('click') ? 'pointer' : 'grab',
        []
    );

    // ------------------------------------------------------------------
    // Debug / test hook: window.__dashDeckMaps[id].
    // ------------------------------------------------------------------
    const drawn = useRef(false);
    const lastDraw = useRef(0);
    const onAfterRender = useCallback(() => {
        drawn.current = true;
        lastDraw.current = performance.now();
    }, []);
    const layerIdsRef = useRef<string[]>([]);
    layerIdsRef.current = deckLayers.map((l) => l.id);

    useEffect(() => {
        if (!id) {
            return undefined;
        }
        const getDeck = () =>
            (deckRef.current && (deckRef.current.deck as import('@deck.gl/core').Deck)) || null;
        return registerDebugApi(id, {
            layerIds: () => [...layerIdsRef.current],
            layerProps: (layerId) => {
                const deck = getDeck();
                const layer =
                    deck &&
                    (deck.props.layers as Layer[]).find((l) => l && (l as Layer).id === layerId);
                return layer ? summarizeLayer(layer as Layer) : null;
            },
            status: () => tracker.snapshot(),
            sourceCreations: () => ({...sourceCreations.current}),
            buildCount: () => buildCount.current,
            allLoaded: () => {
                const deck = getDeck();
                return (
                    Boolean(deck && (deck as unknown as {isInitialized: boolean}).isInitialized) &&
                    (deck as unknown as {layerManager: {getLayers: () => Layer[]}}).layerManager
                        .getLayers()
                        // A layer in error will never load; don't wait on it.
                        .every((l) => {
                            const root = rootLayer(l);
                            const st = root && tracker.snapshot()[root.id];
                            return l.isLoaded || (st && st.state === 'error');
                        })
                );
            },
            drawn: () => drawn.current,
            msSinceLastDraw: () => performance.now() - lastDraw.current,
            project: (lon, lat) => {
                const deck = getDeck();
                const vp = deck && deck.getViewports()[0];
                if (!vp) {
                    return null;
                }
                const [x, y] = vp.project([lon, lat]);
                return [x, y];
            },
            viewState: () => cleanViewState(viewStateRef.current),
            deck: getDeck,
        });
    }, [id, tracker]);

    // ------------------------------------------------------------------
    // Render
    // ------------------------------------------------------------------
    const allAttributions = [
        ...(basemapInfo && basemapInfo.attribution ? [basemapInfo.attribution] : []),
        ...attributions,
    ].filter((a, i, arr) => a && arr.indexOf(a) === i);

    return (
        <div
            id={id}
            ref={container}
            className={className}
            style={{position: 'relative', width: '100%', height: 500, ...(style || {})}}
        >
            <DeckGL
                ref={deckRef as never}
                viewState={viewState as never}
                onViewStateChange={onViewStateChange as never}
                controller={controller}
                layers={allLayers}
                onHover={hoverEnabled ? (onHover as never) : undefined}
                onClick={clickEnabled ? (onClick as never) : undefined}
                onError={onError as never}
                onAfterRender={onAfterRender}
                onLoad={onLoad}
                getCursor={getCursor as never}
            />
            {showAttribution && allAttributions.length > 0 && (
                <div
                    className="dash-deckgl-map-attribution"
                    style={{
                        position: 'absolute',
                        right: 0,
                        bottom: 0,
                        padding: '1px 5px',
                        font: '11px/1.4 sans-serif',
                        color: '#333',
                        background: 'rgba(255,255,255,0.75)',
                        pointerEvents: 'auto',
                        zIndex: 1,
                    }}
                >
                    {allAttributions.join(' | ')}
                </div>
            )}
        </div>
    );
};

export default DeckMap;
