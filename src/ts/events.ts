/**
 * Helpers that keep browser -> Dash event traffic small.
 *
 * Every setProps() can become an HTTP request (one per callback that uses the
 * prop as an Input), so event payloads are:
 *   1. sanitized: deck.gl's PickingInfo holds live, circular objects; only
 *      plain JSON fields are copied out;
 *   2. rounded: 6 decimals of a degree is ~0.1 m; more digits are noise that
 *      defeats de-duplication;
 *   3. rate-limited in the component (throttle for hover, debounce for the
 *      camera).
 */
import type {Layer, PickingInfo} from '@deck.gl/core';
import type {PickPayload} from './types';

export const round = (n: unknown, digits: number): unknown =>
    typeof n === 'number' ? Number(n.toFixed(digits)) : n;

/** The top-level layer (the one whose id Python set) for any sublayer. */
export function rootLayer(layer: Layer | null | undefined): Layer | null {
    let current = layer || null;
    while (current && current.parent) {
        current = current.parent as Layer;
    }
    return current;
}

/** Reduce a deck.gl PickingInfo to plain JSON, or null when nothing was hit. */
export function sanitizePick(info: PickingInfo | null | undefined): PickPayload | null {
    if (!info || !info.coordinate) {
        return null;
    }
    const root = rootLayer(info.layer as Layer | null);
    const out: PickPayload = {
        layerId: root ? root.id : null,
        coordinate: [
            round(info.coordinate[0], 6) as number,
            round(info.coordinate[1], 6) as number,
        ],
        pixel: info.pixel ? [Math.round(info.pixel[0]), Math.round(info.pixel[1])] : null,
    };
    if (info.layer && root && info.layer.id !== root.id) {
        out.sourceLayerId = info.layer.id;
    }
    const tile = (info as unknown as {tile?: {index?: {x: number; y: number; z: number}}}).tile;
    if (tile && tile.index) {
        out.tile = {x: tile.index.x, y: tile.index.y, z: tile.index.z};
    }
    return out;
}

export interface CleanViewState {
    longitude: number;
    latitude: number;
    zoom: number;
    pitch: number;
    bearing: number;
}

/** The viewState fields worth reporting, rounded to drop float noise. */
export function cleanViewState(vs: Record<string, unknown>): CleanViewState {
    return {
        longitude: round(vs.longitude, 6) as number,
        latitude: round(vs.latitude, 6) as number,
        zoom: round(vs.zoom, 3) as number,
        pitch: round(vs.pitch || 0, 2) as number,
        bearing: round(vs.bearing || 0, 2) as number,
    };
}

/** Cheap deep-equality for small JSON values. */
export function sameJSON(a: unknown, b: unknown): boolean {
    return JSON.stringify(a) === JSON.stringify(b);
}

/**
 * Throttle with a trailing call and duplicate suppression: at most one call
 * per `waitMs`, the last value is always delivered, and a value equal (by
 * `key`) to the last one sent is dropped.
 */
export function createThrottle<T>(
    send: (value: T) => void,
    getWaitMs: () => number,
    key: (value: T) => string | null
) {
    let last = 0;
    let lastKey: string | null | undefined;
    let timer: ReturnType<typeof setTimeout> | null = null;
    const call = (value: T) => {
        const k = key(value);
        if (timer) {
            clearTimeout(timer);
            timer = null;
        }
        if (k === lastKey) {
            return;
        }
        const fire = () => {
            timer = null;
            last = Date.now();
            lastKey = k;
            send(value);
        };
        const wait = getWaitMs() - (Date.now() - last);
        if (wait <= 0) {
            fire();
        } else {
            timer = setTimeout(fire, wait);
        }
    };
    call.cancel = () => {
        if (timer) {
            clearTimeout(timer);
        }
        timer = null;
    };
    return call;
}
