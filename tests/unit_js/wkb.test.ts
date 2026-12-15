import {makeVector} from 'apache-arrow';
import type {Data} from 'apache-arrow';
import {describe, expect, it} from 'vitest';
import {decodeWkb} from '../../src/ts/layers/geoarrow/wkb';

// --- WKB writer for tests ---------------------------------------------------
type XY = [number, number];
type Geom =
    | {t: 'Point'; c: XY | null}
    | {t: 'LineString'; c: XY[]}
    | {t: 'Polygon'; c: XY[][]}
    | {t: 'MultiPoint'; c: XY[]}
    | {t: 'MultiLineString'; c: XY[][]}
    | {t: 'MultiPolygon'; c: XY[][][]};

const CODES = {
    Point: 1,
    LineString: 2,
    Polygon: 3,
    MultiPoint: 4,
    MultiLineString: 5,
    MultiPolygon: 6,
};

interface WriteOpts {
    le?: boolean;
    z?: 'iso' | 'ewkb';
    srid?: number;
}

function wkb(g: Geom, opts: WriteOpts = {}): Uint8Array {
    const le = opts.le ?? true;
    const bytes: number[] = [];
    const u32 = (v: number) => {
        const b = new DataView(new ArrayBuffer(4));
        b.setUint32(0, v, le);
        bytes.push(...new Uint8Array(b.buffer));
    };
    const f64 = (v: number) => {
        const b = new DataView(new ArrayBuffer(8));
        b.setFloat64(0, v, le);
        bytes.push(...new Uint8Array(b.buffer));
    };
    const pt = (c: XY) => {
        f64(c[0]);
        f64(c[1]);
        if (opts.z) {
            f64(99); // Z, must be dropped
        }
    };
    const header = (t: keyof typeof CODES, top: boolean) => {
        bytes.push(le ? 1 : 0);
        let code = CODES[t];
        if (opts.z === 'iso') {
            code += 1000;
        } else if (opts.z === 'ewkb') {
            code |= 0x80000000;
        }
        if (top && opts.srid) {
            code |= 0x20000000;
        }
        u32(code >>> 0);
        if (top && opts.srid) {
            u32(opts.srid);
        }
    };
    const write = (g: Geom, top: boolean) => {
        header(g.t, top);
        switch (g.t) {
            case 'Point':
                pt(g.c ?? [NaN, NaN]);
                break;
            case 'LineString':
                u32(g.c.length);
                g.c.forEach(pt);
                break;
            case 'Polygon':
                u32(g.c.length);
                g.c.forEach((r) => {
                    u32(r.length);
                    r.forEach(pt);
                });
                break;
            case 'MultiPoint':
                u32(g.c.length);
                g.c.forEach((c) => write({t: 'Point', c}, false));
                break;
            case 'MultiLineString':
                u32(g.c.length);
                g.c.forEach((c) => write({t: 'LineString', c}, false));
                break;
            case 'MultiPolygon':
                u32(g.c.length);
                g.c.forEach((c) => write({t: 'Polygon', c}, false));
                break;
        }
    };
    write(g, true);
    return new Uint8Array(bytes);
}

/** GeoArrow Data -> nested JS arrays of [x, y]. */
function nested(data: Data): unknown[] {
    const toJs = (v: unknown): unknown => {
        if (v && typeof v === 'object' && 'toArray' in (v as object)) {
            return Array.from(v as Iterable<unknown>, toJs);
        }
        if (ArrayBuffer.isView(v)) {
            return Array.from(v as Float64Array);
        }
        return v;
    };
    return Array.from(makeVector(data) as Iterable<unknown>, toJs);
}

const SQ: XY[] = [
    [0, 0],
    [1, 0],
    [1, 1],
    [0, 1],
    [0, 0],
];
const HOLE: XY[] = [
    [0.2, 0.2],
    [0.2, 0.8],
    [0.8, 0.8],
    [0.2, 0.2],
];

describe('decodeWkb', () => {
    it('decodes points to geoarrow.point', () => {
        const r = decodeWkb([wkb({t: 'Point', c: [1, 2]}), wkb({t: 'Point', c: [3, 4]})], 'point');
        expect(r.geometryType).toBe('point');
        expect(nested(r.data)).toEqual([
            [1, 2],
            [3, 4],
        ]);
    });

    it('promotes points to multipoint when any row is a MultiPoint', () => {
        const r = decodeWkb(
            [
                wkb({t: 'Point', c: [1, 2]}),
                wkb({
                    t: 'MultiPoint',
                    c: [
                        [3, 4],
                        [5, 6],
                    ],
                }),
            ],
            'point'
        );
        expect(r.geometryType).toBe('multipoint');
        expect(nested(r.data)).toEqual([
            [[1, 2]],
            [
                [3, 4],
                [5, 6],
            ],
        ]);
    });

    it('decodes linestrings and multilinestrings', () => {
        const line: XY[] = [
            [0, 0],
            [1, 1],
        ];
        expect(nested(decodeWkb([wkb({t: 'LineString', c: line})], 'line').data)).toEqual([line]);
        const r = decodeWkb(
            [wkb({t: 'LineString', c: line}), wkb({t: 'MultiLineString', c: [line, line]})],
            'line'
        );
        expect(r.geometryType).toBe('multilinestring');
        expect(nested(r.data)).toEqual([[line], [line, line]]);
    });

    it('decodes polygons with holes and promotes to multipolygon', () => {
        const single = decodeWkb([wkb({t: 'Polygon', c: [SQ, HOLE]})], 'polygon');
        expect(single.geometryType).toBe('polygon');
        expect(nested(single.data)).toEqual([[SQ, HOLE]]);
        const mixed = decodeWkb(
            [wkb({t: 'Polygon', c: [SQ, HOLE]}), wkb({t: 'MultiPolygon', c: [[SQ], [SQ]]})],
            'polygon'
        );
        expect(mixed.geometryType).toBe('multipolygon');
        expect(nested(mixed.data)).toEqual([[[SQ, HOLE]], [[SQ], [SQ]]]);
    });

    it('reads big-endian WKB', () => {
        const r = decodeWkb([wkb({t: 'Polygon', c: [SQ]}, {le: false})], 'polygon');
        expect(nested(r.data)).toEqual([[SQ]]);
    });

    it('accepts ISO Z, EWKB Z and EWKB SRID, dropping Z', () => {
        for (const opts of [{z: 'iso'}, {z: 'ewkb', srid: 4326}, {srid: 3857}] as WriteOpts[]) {
            const r = decodeWkb([wkb({t: 'LineString', c: SQ}, opts)], 'line');
            expect(nested(r.data)).toEqual([SQ]);
        }
    });

    it('turns null and empty rows into empty geometries', () => {
        const r = decodeWkb(
            [null, wkb({t: 'Polygon', c: []}), wkb({t: 'Polygon', c: [SQ]})],
            'polygon'
        );
        expect(r.data.length).toBe(3);
        expect(nested(r.data)).toEqual([[], [], [SQ]]);
    });

    it('rejects geometry types that do not fit the layer', () => {
        expect(() => decodeWkb([wkb({t: 'Polygon', c: [SQ]})], 'point')).toThrow(/geometry/i);
        expect(() => decodeWkb([wkb({t: 'Point', c: [0, 0]})], 'polygon')).toThrow(/geometry/i);
    });

    it('rejects GeometryCollection and unknown codes', () => {
        const gc = new Uint8Array([1, 7, 0, 0, 0, 0, 0, 0, 0]);
        expect(() => decodeWkb([gc], 'polygon')).toThrow(/GeometryCollection/);
        const curve = new Uint8Array([1, 8, 0, 0, 0, 0, 0, 0, 0]);
        expect(() => decodeWkb([curve], 'line')).toThrow(/unsupported/i);
    });

    it('rejects truncated input', () => {
        const bytes = wkb({t: 'Polygon', c: [SQ]});
        expect(() => decodeWkb([bytes.slice(0, 20)], 'polygon')).toThrow(/truncated|bounds/i);
    });
});
