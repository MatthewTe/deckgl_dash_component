import type {BaseLayerSpec, CommonProps} from '../types';

/** Props every layer type gets, taken from the spec when present. */
export function commonProps(id: string, spec: BaseLayerSpec): CommonProps {
    const out: CommonProps = {id, pickable: spec.pickable !== false};
    if (typeof spec.opacity === 'number') {
        out.opacity = spec.opacity;
    }
    if (typeof spec.visible === 'boolean') {
        out.visible = spec.visible;
    }
    return out;
}

/** Copy the listed keys from spec to a props object when defined. */
export function pick(spec: BaseLayerSpec, keys: string[]): Record<string, unknown> {
    const out: Record<string, unknown> = {};
    for (const k of keys) {
        if (spec[k] !== undefined && spec[k] !== null) {
            out[k] = spec[k];
        }
    }
    return out;
}

export function requireString(spec: BaseLayerSpec, key: string): void {
    if (typeof spec[key] !== 'string' || !(spec[key] as string)) {
        throw new Error(`"${spec.type}" layer requires a non-empty string "${key}"`);
    }
}

/** Tiled layer props forwarded as-is (TileLayer and raster tile layers). */
export const TILE_KEYS = ['maxRequests', 'debounceTime', 'minZoom', 'maxZoom', 'maxCacheSize'];

export function isColor(v: unknown): boolean {
    return (
        Array.isArray(v) &&
        (v.length === 3 || v.length === 4) &&
        v.every((c) => typeof c === 'number')
    );
}

/**
 * Resolve a possibly relative URL (e.g. '/assets/x.tif', or a Dash route)
 * against the page, because some loaders (deck.gl-raster) require absolute
 * URLs. XYZ template braces survive resolution.
 */
export function absoluteUrl(url: string): string {
    if (/^[a-z][a-z0-9+.-]*:/i.test(url) || typeof document === 'undefined') {
        return url;
    }
    return new URL(url, document.baseURI).href.replace(/%7B/gi, '{').replace(/%7D/gi, '}');
}
