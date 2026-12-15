/**
 * Read-only introspection hook: `window.__dashDeckMaps[<component id>]`.
 *
 * WebGL output is hard to assert on, so the UI test suite (and anyone
 * debugging in the browser console) reads the component's state from here:
 * which deck.gl layers exist, their key props, load status, and how many
 * times each layer's source was created (to prove style updates do not
 * reload data). It holds no state of its own and costs nothing when unused.
 */
import type {Deck, Layer} from '@deck.gl/core';
import type {LayerStatus} from './types';

export interface DeckMapDebugApi {
    /** Top-level layer ids in draw order (bottom first), basemap excluded. */
    layerIds: () => string[];
    /** A JSON-safe summary of one top-level deck.gl layer, or null. */
    layerProps: (id: string) => Record<string, unknown> | null;
    /** Current per-layer status (same value as the `layerStatus` prop). */
    status: () => Record<string, LayerStatus>;
    /** How many times each layer's source object was created. */
    sourceCreations: () => Record<string, number>;
    /** How many times the layer list was rebuilt (React memo runs). */
    buildCount: () => number;
    /** True when deck.gl reports all layers (and their tiles) loaded; layers in error are skipped. */
    allLoaded: () => boolean;
    /** Has the deck finished its first draw? */
    drawn: () => boolean;
    /** Milliseconds since deck.gl last drew a frame. */
    msSinceLastDraw: () => number;
    /** Screen position (CSS px, relative to the map) of a lon/lat. */
    project: (lon: number, lat: number) => [number, number] | null;
    /** Current (local) camera, rounded. */
    viewState: () => {[key: string]: number} | object;
    /** The underlying deck.gl Deck, for ad-hoc debugging only. */
    deck: () => Deck | null;
}

declare global {
    interface Window {
        __dashDeckMaps?: Record<string, DeckMapDebugApi>;
    }
}

const SUMMARY_KEYS = [
    'opacity',
    'visible',
    'pickable',
    'filled',
    'stroked',
    'radiusMinPixels',
    'lineWidthMinPixels',
];

export function summarizeLayer(layer: Layer): Record<string, unknown> {
    const props = layer.props as unknown as Record<string, unknown>;
    const out: Record<string, unknown> = {
        id: layer.id,
        className: (layer.constructor as {layerName?: string}).layerName || layer.constructor.name,
        isLoaded: layer.isLoaded,
    };
    for (const k of SUMMARY_KEYS) {
        if (props[k] !== undefined) {
            out[k] = props[k];
        }
    }
    return out;
}

export function registerDebugApi(id: string, api: DeckMapDebugApi): () => void {
    if (typeof window === 'undefined') {
        return () => undefined;
    }
    window.__dashDeckMaps = window.__dashDeckMaps || {};
    window.__dashDeckMaps[id] = api;
    return () => {
        if (window.__dashDeckMaps && window.__dashDeckMaps[id] === api) {
            delete window.__dashDeckMaps[id];
        }
    };
}
