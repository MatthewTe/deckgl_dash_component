/**
 * Per-layer load status: {id: {state: 'loading'|'ready'|'error', message?,
 * tileErrors?}}.
 *
 * Updates come from deck.gl callbacks and from the render that builds a
 * layer, so they are coalesced and flushed asynchronously: setProps is never
 * called during a React render, and a burst of tile errors becomes one
 * update.
 */
import type {LayerState, LayerStatus} from './types';

export class StatusTracker {
    private status: Record<string, LayerStatus> = {};
    private timer: ReturnType<typeof setTimeout> | null = null;
    private listener: (s: Record<string, LayerStatus>) => void;
    private flushDelayMs: number;

    constructor(listener: (s: Record<string, LayerStatus>) => void, flushDelayMs = 30) {
        this.listener = listener;
        this.flushDelayMs = flushDelayMs;
    }

    get(id: string): LayerStatus | undefined {
        return this.status[id];
    }

    snapshot(): Record<string, LayerStatus> {
        return JSON.parse(JSON.stringify(this.status));
    }

    set(id: string, state: LayerState, message?: string): void {
        const prev = this.status[id];
        // A layer that failed stays failed until its source changes, which
        // resets it with `reset`. Late "ready" callbacks must not hide errors.
        if (prev && prev.state === 'error' && state === 'ready') {
            return;
        }
        if (prev && prev.state === state && prev.message === message) {
            return;
        }
        const next: LayerStatus = {state};
        if (message) {
            next.message = message;
        }
        if (prev && prev.tileErrors && state !== 'loading') {
            next.tileErrors = prev.tileErrors;
        }
        this.status = {...this.status, [id]: next};
        this.schedule();
    }

    /** New source: start over at 'loading' (or 'ready' for inline data). */
    reset(id: string, state: LayerState, message?: string): void {
        const next: LayerStatus = {state};
        if (message) {
            next.message = message;
        }
        this.status = {...this.status, [id]: next};
        this.schedule();
    }

    tileError(id: string): void {
        const prev = this.status[id] || {state: 'loading' as LayerState};
        this.status = {...this.status, [id]: {...prev, tileErrors: (prev.tileErrors || 0) + 1}};
        this.schedule();
    }

    remove(ids: string[]): void {
        if (!ids.some((id) => id in this.status)) {
            return;
        }
        const next = {...this.status};
        ids.forEach((id) => delete next[id]);
        this.status = next;
        this.schedule();
    }

    dispose(): void {
        if (this.timer) {
            clearTimeout(this.timer);
        }
        this.timer = null;
    }

    private schedule(): void {
        if (this.timer) {
            return;
        }
        this.timer = setTimeout(() => {
            this.timer = null;
            this.listener(this.snapshot());
        }, this.flushDelayMs);
    }
}
