import {afterEach, beforeEach, describe, expect, it, vi} from 'vitest';
import {cleanViewState, createThrottle, rootLayer, sanitizePick} from '../../src/ts/events';

const layer = (id: string, parent: unknown = null) => ({id, parent}) as never;

describe('rootLayer', () => {
    it('walks up to the top-level layer', () => {
        const root = layer('dem');
        const sub = layer('dem-tile-1', layer('dem-tiles', root));
        expect(rootLayer(sub)!.id).toBe('dem');
    });
});

describe('sanitizePick', () => {
    it('returns null without a coordinate', () => {
        expect(sanitizePick({} as never)).toBeNull();
        expect(sanitizePick(null)).toBeNull();
    });

    it('copies only plain, rounded fields', () => {
        const root = layer('dem');
        const out = sanitizePick({
            coordinate: [10.123456789, 45.987654321],
            pixel: [10.6, 20.2],
            layer: layer('dem-sub', root),
            tile: {index: {x: 1, y: 2, z: 3}},
            object: {huge: 'object'},
        } as never);
        expect(out).toEqual({
            layerId: 'dem',
            coordinate: [10.123457, 45.987654],
            pixel: [11, 20],
            sourceLayerId: 'dem-sub',
            tile: {x: 1, y: 2, z: 3},
        });
    });
});

describe('cleanViewState', () => {
    it('keeps camera fields only, rounded', () => {
        expect(
            cleanViewState({
                longitude: 1.23456789,
                latitude: 2.1,
                zoom: 3.14159,
                width: 300,
                transitionDuration: 5,
            })
        ).toEqual({longitude: 1.234568, latitude: 2.1, zoom: 3.142, pitch: 0, bearing: 0});
    });
});

describe('createThrottle', () => {
    beforeEach(() => {
        vi.useFakeTimers();
    });
    afterEach(() => {
        vi.useRealTimers();
    });

    it('sends at most once per window and always delivers the last value', () => {
        const sent: number[] = [];
        const t = createThrottle<number>(
            (v) => sent.push(v),
            () => 100,
            (v) => String(v)
        );
        t(1);
        t(2);
        t(3);
        expect(sent).toEqual([1]);
        vi.advanceTimersByTime(100);
        expect(sent).toEqual([1, 3]);
    });

    it('drops duplicates of the last value sent', () => {
        const sent: number[] = [];
        const t = createThrottle<number>(
            (v) => sent.push(v),
            () => 0,
            (v) => String(v)
        );
        t(1);
        t(1);
        expect(sent).toEqual([1]);
    });

    it('cancel drops a pending trailing call', () => {
        const sent: number[] = [];
        const t = createThrottle<number>(
            (v) => sent.push(v),
            () => 100,
            (v) => String(v)
        );
        t(1);
        t(2);
        t.cancel();
        vi.advanceTimersByTime(200);
        expect(sent).toEqual([1]);
    });
});
