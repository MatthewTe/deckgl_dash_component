/**
 * WKB -> native GeoArrow, in the browser, for GeoParquet files and Arrow
 * responses whose geometry is WKB (e.g. PostGIS `ST_AsBinary`).
 *
 * Decodes Point, LineString, Polygon and their Multi* types into interleaved
 * coordinates (`FixedSizeList[2]<Float64>`) with `List` offsets, the layout
 * deck.gl-geoarrow draws without conversion. ISO and EWKB Z/M flags and EWKB
 * SRIDs are accepted; Z and M are dropped. If any row is a Multi* type, every
 * row is promoted to it. Null and empty rows become empty geometries.
 *
 * Runs once per data load on the main thread, with cost proportional to the
 * vertex count (see docs/LAYERS.md).
 */
import {Field, FixedSizeList, Float64, List, makeData} from 'apache-arrow';
import type {Binary, Data, LargeBinary} from 'apache-arrow';

export type GeometryFamily = 'point' | 'line' | 'polygon';
export type GeometryType =
    | 'point'
    | 'multipoint'
    | 'linestring'
    | 'multilinestring'
    | 'polygon'
    | 'multipolygon';

export interface DecodedGeometry {
    data: Data;
    geometryType: GeometryType;
}

const NAMES = [
    '',
    'Point',
    'LineString',
    'Polygon',
    'MultiPoint',
    'MultiLineString',
    'MultiPolygon',
    'GeometryCollection',
];
const FAMILY_CODES: Record<GeometryFamily, [number, number]> = {
    point: [1, 4],
    line: [2, 5],
    polygon: [3, 6],
};
const FAMILY_TYPES: Record<GeometryFamily, [GeometryType, GeometryType]> = {
    point: ['point', 'multipoint'],
    line: ['linestring', 'multilinestring'],
    polygon: ['polygon', 'multipolygon'],
};
// Levels of nesting below the row in the Multi* layout.
const DEPTH: Record<GeometryFamily, number> = {point: 1, line: 2, polygon: 3};

/** Growable Float64 buffer. */
class Coords {
    buf = new Float64Array(1024);
    n = 0;
    push(x: number, y: number) {
        if (this.n + 2 > this.buf.length) {
            const next = new Float64Array(this.buf.length * 2);
            next.set(this.buf);
            this.buf = next;
        }
        this.buf[this.n++] = x;
        this.buf[this.n++] = y;
    }
    get count() {
        return this.n / 2;
    }
}

/** Growable Int32 offsets, starting at 0. */
class Offsets {
    buf = new Int32Array(256);
    n = 1;
    push(v: number) {
        if (this.n >= this.buf.length) {
            const next = new Int32Array(this.buf.length * 2);
            next.set(this.buf);
            this.buf = next;
        }
        this.buf[this.n++] = v;
    }
    get last() {
        return this.buf[this.n - 1];
    }
    array(): Int32Array {
        return this.buf.slice(0, this.n);
    }
}

class Reader {
    private view: DataView;
    pos = 0;
    le = true;
    constructor(bytes: Uint8Array) {
        this.view = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
    }
    order() {
        this.le = this.view.getUint8(this.pos++) === 1;
    }
    u32() {
        const v = this.view.getUint32(this.pos, this.le);
        this.pos += 4;
        return v;
    }
    f64() {
        const v = this.view.getFloat64(this.pos, this.le);
        this.pos += 8;
        return v;
    }
}

interface Header {
    code: number;
    dims: number;
}

function readHeader(r: Reader): Header {
    r.order();
    let raw = r.u32();
    let z = false;
    let m = false;
    // EWKB flags.
    if (raw & 0x80000000) z = true;
    if (raw & 0x40000000) m = true;
    if (raw & 0x20000000) r.u32(); // SRID, ignored
    raw &= 0x0fffffff;
    // ISO: 1000s = Z, 2000s = M, 3000s = ZM.
    const iso = Math.floor(raw / 1000);
    if (iso === 1 || iso === 3) z = true;
    if (iso === 2 || iso === 3) m = true;
    return {code: raw % 1000, dims: 2 + (z ? 1 : 0) + (m ? 1 : 0)};
}

function readPoints(r: Reader, count: number, dims: number, coords: Coords): number {
    let kept = 0;
    for (let i = 0; i < count; i++) {
        const x = r.f64();
        const y = r.f64();
        for (let d = 2; d < dims; d++) r.f64();
        coords.push(x, y);
        kept++;
    }
    return kept;
}

/**
 * Decode WKB rows for a layer of `family`. Throws on a geometry type that
 * doesn't fit the family, GeometryCollection, curves, and truncated input.
 */
export function decodeWkb(rows: (Uint8Array | null)[], family: GeometryFamily): DecodedGeometry {
    const [single, multi] = FAMILY_CODES[family];
    const depth = DEPTH[family];
    const coords = new Coords();
    // levels[0]: per row (elements of the Multi); levels[depth-1]: vertices.
    const levels = Array.from({length: depth}, () => new Offsets());
    let sawMulti = false;

    const checkCode = (code: number, i: number) => {
        if (code === 7) {
            throw new Error(`row ${i}: GeometryCollection is not supported`);
        }
        if (code < 1 || code > 7) {
            throw new Error(`row ${i}: unsupported WKB geometry type ${code}`);
        }
        if (code !== single && code !== multi) {
            throw new Error(
                `row ${i}: geometry type ${NAMES[code]} does not match a ${family} layer ` +
                    `(expects ${NAMES[single]} or ${NAMES[multi]})`
            );
        }
    };

    // One single-part geometry (Point / LineString / Polygon) into the
    // levels below the row level.
    const readPart = (r: Reader, h: Header) => {
        if (family === 'point') {
            const x = r.f64();
            const y = r.f64();
            for (let d = 2; d < h.dims; d++) r.f64();
            if (Number.isNaN(x) && Number.isNaN(y)) {
                return false; // empty point
            }
            coords.push(x, y);
            return true;
        }
        if (family === 'line') {
            readPoints(r, r.u32(), h.dims, coords);
            levels[1].push(coords.count);
            return true;
        }
        const rings = r.u32();
        for (let k = 0; k < rings; k++) {
            readPoints(r, r.u32(), h.dims, coords);
            levels[2].push(coords.count);
        }
        levels[1].push(levels[2].n - 1);
        return true;
    };

    for (let i = 0; i < rows.length; i++) {
        const bytes = rows[i];
        if (bytes && bytes.byteLength) {
            try {
                const r = new Reader(bytes);
                const h = readHeader(r);
                checkCode(h.code, i);
                if (h.code === multi) {
                    sawMulti = true;
                    const parts = r.u32();
                    for (let p = 0; p < parts; p++) {
                        const ph = readHeader(r);
                        if (ph.code !== single) {
                            throw new Error(
                                `row ${i}: ${NAMES[multi]} contains a ${NAMES[ph.code] || ph.code}`
                            );
                        }
                        readPart(r, ph);
                    }
                } else {
                    readPart(r, h);
                }
            } catch (err) {
                if (err instanceof RangeError) {
                    throw new Error(`row ${i}: WKB is truncated`);
                }
                throw err;
            }
        }
        // Close the row: number of elements at the level below the row.
        levels[0].push(depth === 1 ? coords.count : levels[1].n - 1);
    }

    return sawMulti
        ? {data: buildNested(coords, levels, family, true), geometryType: FAMILY_TYPES[family][1]}
        : {
              data: collapse(coords, levels, family, rows.length),
              geometryType: FAMILY_TYPES[family][0],
          };
}

const COORD_TYPE = new FixedSizeList(2, new Field('xy', new Float64(), false));

function coordData(coords: Coords, length = coords.count): Data {
    const values = makeData({
        type: new Float64(),
        length: length * 2,
        data: coords.buf.slice(0, length * 2),
    });
    return makeData({type: COORD_TYPE, length, nullCount: 0, child: values});
}

function list(name: string, child: Data, offsets: Int32Array): Data {
    return makeData({
        type: new List(new Field(name, child.type, false)),
        length: offsets.length - 1,
        nullCount: 0,
        valueOffsets: offsets,
        child,
    });
}

const LEVEL_NAMES: Record<GeometryFamily, string[]> = {
    point: ['points'],
    line: ['linestrings', 'vertices'],
    polygon: ['polygons', 'rings', 'vertices'],
};

/** Multi* layout: one List per level, innermost first. */
function buildNested(
    coords: Coords,
    levels: Offsets[],
    family: GeometryFamily,
    multi: boolean
): Data {
    const names = LEVEL_NAMES[family];
    let data = coordData(coords);
    for (let l = levels.length - 1; l >= (multi ? 0 : 1); l--) {
        data = list(names[l], data, levels[l].array());
    }
    return data;
}

/** No row was Multi*: drop the outer level (each row has 0 or 1 parts). */
function collapse(coords: Coords, levels: Offsets[], family: GeometryFamily, rows: number): Data {
    if (family === 'point') {
        // One coordinate per row; empty rows become NaN points.
        const out = new Coords();
        const offs = levels[0].buf;
        for (let i = 0; i < rows; i++) {
            if (offs[i + 1] > offs[i]) {
                const k = offs[i] * 2;
                out.push(coords.buf[k], coords.buf[k + 1]);
            } else {
                out.push(NaN, NaN);
            }
        }
        return coordData(out);
    }
    // Row i's single part is part index offs[i] (if present): its children
    // span levels[1][offs[i]] .. levels[1][offs[i+1]].
    const offs = levels[0].buf;
    const partOffsets = levels[1].buf;
    const rowOffsets = new Int32Array(rows + 1);
    for (let i = 0; i < rows; i++) {
        rowOffsets[i + 1] = offs[i + 1] > offs[i] ? partOffsets[offs[i + 1]] : rowOffsets[i];
    }
    const collapsed = [new Offsets(), ...levels.slice(2)];
    collapsed[0].buf = rowOffsets;
    collapsed[0].n = rowOffsets.length;
    const names = LEVEL_NAMES[family].slice(1);
    let data = coordData(coords);
    for (let l = collapsed.length - 1; l >= 0; l--) {
        data = list(names[l], data, collapsed[l].array());
    }
    return data;
}

/** The rows of an Arrow Binary / LargeBinary column chunk. */
export function binaryRows(data: Data<Binary | LargeBinary>): (Uint8Array | null)[] {
    const offsets = data.valueOffsets as Int32Array | BigInt64Array;
    const values = data.values as Uint8Array;
    const out: (Uint8Array | null)[] = new Array(data.length);
    for (let i = 0; i < data.length; i++) {
        if (data.nullCount && !data.getValid(i)) {
            out[i] = null;
            continue;
        }
        const start = Number(offsets[i]);
        const end = Number(offsets[i + 1]);
        out[i] = values.subarray(start, end);
    }
    return out;
}
