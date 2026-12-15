import {describe, expect, it, vi} from 'vitest';
import {reconcile, resolveOrder} from '../../src/ts/cache';
import type {CacheEntry} from '../../src/ts/cache';
import type {BaseLayerSpec, LayerType} from '../../src/ts/types';

describe('resolveOrder', () => {
    it('uses insertion order when no order is given', () => {
        expect(resolveOrder({a: {}, b: {}, c: {}}, undefined)).toEqual(['a', 'b', 'c']);
    });

    it('puts listed ids first and unlisted ones on top', () => {
        expect(resolveOrder({a: {}, b: {}, c: {}}, ['c', 'a'])).toEqual(['c', 'a', 'b']);
    });

    it('ignores ids that no longer exist and duplicates', () => {
        expect(resolveOrder({a: {}, b: {}}, ['x', 'b', 'b'])).toEqual(['b', 'a']);
    });

    it('skips null entries (e.g. a layer set to None)', () => {
        expect(resolveOrder({a: {}, b: null}, undefined)).toEqual(['a']);
    });

    it('handles missing layers', () => {
        expect(resolveOrder(null, ['a'])).toEqual([]);
    });
});

function fakeType(overrides: Partial<LayerType> = {}): LayerType {
    return {
        type: 'fake',
        sourceKey: (spec) => String(spec.url),
        makeSource: vi.fn((spec: BaseLayerSpec) => ({url: spec.url})),
        build: vi.fn(),
        ...overrides,
    } as LayerType;
}

let n = 0;

function run(
    prev: Map<string, CacheEntry<string>>,
    layers: Record<string, BaseLayerSpec>,
    type: LayerType,
    order?: string[]
) {
    return reconcile<string>(prev, layers, order, {
        registry: {fake: type},
        build: (id) => `${id}#${++n}`,
    });
}

describe('reconcile', () => {
    it('reuses the layer instance when the spec is unchanged', () => {
        const type = fakeType();
        const layers = {a: {type: 'fake', url: 'u1'}};
        const r1 = run(new Map(), layers, type);
        const r2 = run(r1.cache, {a: {type: 'fake', url: 'u1'}}, type);
        expect(r2.cache.get('a')!.layer).toBe(r1.cache.get('a')!.layer);
        expect(r2.cache.get('a')!.rebuilt).toBe(false);
        expect(type.makeSource).toHaveBeenCalledTimes(1);
    });

    it('keeps the source object on style-only changes', () => {
        const type = fakeType();
        const r1 = run(new Map(), {a: {type: 'fake', url: 'u1', opacity: 1}}, type);
        const r2 = run(r1.cache, {a: {type: 'fake', url: 'u1', opacity: 0.5}}, type);
        const e1 = r1.cache.get('a')!;
        const e2 = r2.cache.get('a')!;
        expect(e2.rebuilt).toBe(true);
        expect(e2.newSource).toBe(false);
        expect(e2.source).toBe(e1.source);
        expect(e2.layer).not.toBe(e1.layer);
    });

    it('creates a new source when the source key changes', () => {
        const type = fakeType();
        const r1 = run(new Map(), {a: {type: 'fake', url: 'u1'}}, type);
        const r2 = run(r1.cache, {a: {type: 'fake', url: 'u2'}}, type);
        expect(r2.cache.get('a')!.newSource).toBe(true);
        expect(r2.cache.get('a')!.source).not.toBe(r1.cache.get('a')!.source);
    });

    it('reports removed ids and drops their entries', () => {
        const type = fakeType();
        const r1 = run(new Map(), {a: {type: 'fake', url: 'u'}, b: {type: 'fake', url: 'v'}}, type);
        const r2 = run(r1.cache, {b: {type: 'fake', url: 'v'}}, type);
        expect(r2.removed).toEqual(['a']);
        expect([...r2.cache.keys()]).toEqual(['b']);
    });

    it('isolates a failing layer', () => {
        const type = fakeType({
            validate: (spec) => {
                if (!spec.url) {
                    throw new Error('url required');
                }
            },
        });
        const r = run(new Map(), {bad: {type: 'fake'}, good: {type: 'fake', url: 'u'}}, type);
        expect(r.cache.get('bad')!.error).toBe('url required');
        expect(r.cache.get('bad')!.layer).toBeNull();
        expect(r.cache.get('good')!.layer).toBeTruthy();
    });

    it('flags unknown layer types', () => {
        const r = run(new Map(), {a: {type: 'nope'}}, fakeType());
        expect(r.cache.get('a')!.error).toMatch(/Unknown layer type "nope"/);
    });

    it('does not share sources across layer types with equal keys', () => {
        const a = fakeType({type: 'fake'});
        const r1 = reconcile<string>(new Map(), {x: {type: 'fake', url: 'u'}}, undefined, {
            registry: {fake: a, other: {...a, type: 'other'} as LayerType},
            build: () => 'l',
        });
        const r2 = reconcile<string>(r1.cache, {x: {type: 'other', url: 'u'}}, undefined, {
            registry: {fake: a, other: {...a, type: 'other'} as LayerType},
            build: () => 'l',
        });
        expect(r2.cache.get('x')!.newSource).toBe(true);
    });

    it('applies layerOrder', () => {
        const type = fakeType();
        const r = run(new Map(), {a: {type: 'fake', url: '1'}, b: {type: 'fake', url: '2'}}, type, [
            'b',
        ]);
        expect(r.ids).toEqual(['b', 'a']);
    });
});

describe('reconcile force', () => {
    it('rebuilds a forced layer but keeps its source', () => {
        const type = fakeType();
        const layers = {a: {type: 'fake', url: 'u'}, b: {type: 'fake', url: 'v'}};
        const r1 = run(new Map(), layers, type);
        const r2 = reconcile<string>(r1.cache, layers, undefined, {
            registry: {fake: type},
            build: (id) => `${id}#forced`,
            force: new Set(['a']),
        });
        expect(r2.cache.get('a')!.layer).toBe('a#forced');
        expect(r2.cache.get('a')!.source).toBe(r1.cache.get('a')!.source);
        expect(r2.cache.get('b')!.rebuilt).toBe(false);
    });
});
