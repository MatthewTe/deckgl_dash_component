/**
 * Layer reconciliation: turn the `layers` dict + `layerOrder` list from Dash
 * into an ordered list of deck.gl layers, reusing as much as possible.
 *
 * Dash hands the component freshly deserialized JSON on every update, while
 * deck.gl compares layer props with `===`. Without this cache, every Patch
 * (e.g. an opacity change) would hand deck.gl a "new" data/source object and
 * reload every tile. Per layer id:
 *
 *   spec JSON unchanged            -> reuse the exact layer instance
 *   only non-source fields changed -> new layer instance, same source object
 *   source fields changed          -> new source, data loads again
 *
 * This module is pure (no React, no deck.gl rendering) so it is unit tested
 * directly; see tests/unit_js/cache.test.ts.
 */
import type {BaseLayerSpec, LayerType} from './types';

/**
 * Draw order, bottom first. Ids in `order` come first (unknown ids are
 * ignored); layers missing from `order` are drawn above them in the order
 * they appear in `layers` (insertion order). So adding or removing a layer
 * never requires touching `layerOrder`.
 */
export function resolveOrder(
    layers: Record<string, unknown> | null | undefined,
    order: string[] | null | undefined
): string[] {
    if (!layers) {
        return [];
    }
    const ids = Object.keys(layers).filter((id) => layers[id]);
    const present = new Set(ids);
    const out: string[] = [];
    const seen = new Set<string>();
    for (const id of order || []) {
        if (present.has(id) && !seen.has(id)) {
            out.push(id);
            seen.add(id);
        }
    }
    for (const id of ids) {
        if (!seen.has(id)) {
            out.push(id);
        }
    }
    return out;
}

export interface CacheEntry<L = unknown> {
    specKey: string;
    srcKey: string | null;
    source: unknown;
    /** The built layer, or null if building failed. */
    layer: L | null;
    error: string | null;
    /** True when this render created a new source (data will (re)load). */
    newSource: boolean;
    /** True when this render built a new layer instance. */
    rebuilt: boolean;
}

export interface ReconcileResult<L> {
    cache: Map<string, CacheEntry<L>>;
    /** Ordered (bottom first) ids that have an entry. */
    ids: string[];
    /** Ids whose entries disappeared this render. */
    removed: string[];
}

export interface ReconcileOptions<L> {
    registry: Record<string, LayerType>;
    /** Build a layer; may throw, which marks that one layer as failed. */
    build: (id: string, spec: BaseLayerSpec, type: LayerType, source: unknown) => L;
    /** Ids to rebuild even if their spec is unchanged (source is kept). */
    force?: ReadonlySet<string> | 'all';
}

export function reconcile<L>(
    prev: Map<string, CacheEntry<L>>,
    layers: Record<string, BaseLayerSpec> | null | undefined,
    order: string[] | null | undefined,
    {registry, build, force}: ReconcileOptions<L>
): ReconcileResult<L> {
    const forced = (id: string) => force === 'all' || Boolean(force && force.has(id));
    const next = new Map<string, CacheEntry<L>>();
    const ids = resolveOrder(layers, order);
    for (const id of ids) {
        const spec = (layers as Record<string, BaseLayerSpec>)[id];
        const specKey = JSON.stringify(spec);
        const old = prev.get(id);
        if (old && old.specKey === specKey && !forced(id)) {
            next.set(id, {...old, newSource: false, rebuilt: false});
            continue;
        }
        const type = registry[spec.type];
        if (!type) {
            next.set(id, {
                specKey,
                srcKey: null,
                source: null,
                layer: null,
                error: `Unknown layer type "${spec.type}"`,
                newSource: false,
                rebuilt: true,
            });
            continue;
        }
        let srcKey: string | null = null;
        let source: unknown = null;
        let newSource = false;
        let layer: L | null = null;
        let error: string | null = null;
        try {
            if (type.validate) {
                type.validate(spec);
            }
            srcKey = type.type + ':' + type.sourceKey(spec);
            if (old && old.srcKey === srcKey) {
                source = old.source;
            } else {
                source = type.makeSource(spec);
                newSource = true;
            }
            layer = build(id, spec, type, source);
        } catch (e) {
            error = e instanceof Error ? e.message : String(e);
            layer = null;
        }
        next.set(id, {specKey, srcKey, source, layer, error, newSource, rebuilt: true});
    }
    const removed = [...prev.keys()].filter((id) => !next.has(id));
    return {cache: next, ids, removed};
}
