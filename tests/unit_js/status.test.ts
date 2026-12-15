import {afterEach, beforeEach, describe, expect, it, vi} from 'vitest';
import {StatusTracker} from '../../src/ts/status';

describe('StatusTracker', () => {
    beforeEach(() => {
        vi.useFakeTimers();
    });
    afterEach(() => {
        vi.useRealTimers();
    });

    it('coalesces updates into one asynchronous flush', () => {
        const flushes: unknown[] = [];
        const t = new StatusTracker((s) => flushes.push(s), 30);
        t.reset('a', 'loading');
        t.set('a', 'ready');
        t.reset('b', 'loading');
        expect(flushes).toEqual([]);
        vi.advanceTimersByTime(30);
        expect(flushes).toEqual([{a: {state: 'ready'}, b: {state: 'loading'}}]);
    });

    it('does not flush when nothing changed', () => {
        const listener = vi.fn();
        const t = new StatusTracker(listener, 30);
        t.reset('a', 'ready');
        vi.advanceTimersByTime(30);
        t.set('a', 'ready');
        vi.advanceTimersByTime(30);
        expect(listener).toHaveBeenCalledTimes(1);
    });

    it('a late ready does not hide an error until reset', () => {
        const t = new StatusTracker(() => undefined, 30);
        t.set('a', 'error', 'boom');
        t.set('a', 'ready');
        expect(t.get('a')).toEqual({state: 'error', message: 'boom'});
        t.reset('a', 'loading');
        t.set('a', 'ready');
        expect(t.get('a')).toEqual({state: 'ready'});
    });

    it('counts tile errors and keeps them when ready', () => {
        const t = new StatusTracker(() => undefined, 30);
        t.reset('a', 'loading');
        t.tileError('a');
        t.tileError('a');
        t.set('a', 'ready');
        expect(t.get('a')).toEqual({state: 'ready', tileErrors: 2});
    });

    it('removes ids', () => {
        const t = new StatusTracker(() => undefined, 30);
        t.reset('a', 'ready');
        t.remove(['a']);
        expect(t.snapshot()).toEqual({});
    });
});
