/**
 * Arrow row -> plain JSON for click/hover payloads. Geometry and binary
 * columns are left out (large, and not JSON); everything else is converted to
 * values Dash can serialize.
 */
import {Vector} from 'apache-arrow';

const MAX_SAFE = BigInt(Number.MAX_SAFE_INTEGER);

/** Convert an Arrow value to JSON-safe data. Returns undefined to drop it. */
export function toPlain(v: unknown): unknown {
    if (v === null || v === undefined) {
        return null;
    }
    if (typeof v === 'bigint') {
        return v <= MAX_SAFE && v >= -MAX_SAFE ? Number(v) : v.toString();
    }
    if (typeof v === 'number') {
        return Number.isFinite(v) ? v : null;
    }
    if (typeof v === 'string' || typeof v === 'boolean') {
        return v;
    }
    if (v instanceof Date) {
        return v.toISOString();
    }
    if (v instanceof Uint8Array && !(v instanceof Uint8ClampedArray)) {
        // Binary values (WKB, blobs): not JSON. A uint8 list vector is
        // iterated as a Vector below, not seen here.
        return undefined;
    }
    if (ArrayBuffer.isView(v)) {
        return Array.from(v as unknown as ArrayLike<unknown>, toPlain);
    }
    // List / FixedSizeList values. (Struct rows are objects with toJSON.)
    if (v instanceof Vector) {
        return Array.from(v, toPlain);
    }
    if (Array.isArray(v)) {
        return v.map(toPlain);
    }
    if (typeof v === 'object') {
        const src =
            typeof (v as {toJSON?: unknown}).toJSON === 'function'
                ? (v as {toJSON: () => Record<string, unknown>}).toJSON()
                : (v as Record<string, unknown>);
        const out: Record<string, unknown> = {};
        for (const [k, val] of Object.entries(src)) {
            const p = toPlain(val);
            if (p !== undefined) {
                out[k] = p;
            }
        }
        return out;
    }
    return undefined;
}

/** A StructRowProxy (or any row object) to JSON, without `geometryColumn`. */
export function rowToJSON(row: unknown, geometryColumn: string): Record<string, unknown> {
    if (!row || typeof row !== 'object') {
        return {};
    }
    const plain = toPlain(row) as Record<string, unknown>;
    delete plain[geometryColumn];
    return plain;
}
