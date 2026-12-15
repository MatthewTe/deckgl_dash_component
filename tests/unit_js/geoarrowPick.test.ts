import {
    Binary,
    tableFromArrays,
    vectorFromArray,
    Struct,
    Field,
    Int32,
    Utf8,
    makeTable,
} from 'apache-arrow';
import {describe, expect, it} from 'vitest';
import {rowToJSON, toPlain} from '../../src/ts/layers/geoarrow/pick';

describe('toPlain', () => {
    it('converts BigInt, Date and typed arrays to JSON values', () => {
        expect(toPlain(5n)).toBe(5);
        expect(toPlain(2n ** 60n)).toBe('1152921504606846976');
        expect(toPlain(new Date(Date.UTC(2026, 0, 2)))).toBe('2026-01-02T00:00:00.000Z');
        expect(toPlain(new Float32Array([1, 2]))).toEqual([1, 2]);
        expect(toPlain(new BigInt64Array([3n]))).toEqual([3]);
        expect(toPlain(NaN)).toBeNull();
        expect(toPlain({a: 1n, b: [new Date(0)]})).toEqual({a: 1, b: ['1970-01-01T00:00:00.000Z']});
    });
});

describe('rowToJSON', () => {
    it('drops the geometry and binary columns and converts the rest', () => {
        const table = tableFromArrays({
            name: ['a', 'b'],
            id: new BigInt64Array([1n, 2n]),
            score: new Float64Array([0.5, 1.5]),
        });
        const withGeom = makeTable({
            ...Object.fromEntries(
                table.schema.fields.map((f) => [f.name, table.getChild(f.name as never)!.data[0]])
            ),
            geometry: vectorFromArray([
                [1, 2],
                [3, 4],
            ]).data[0],
            raw: vectorFromArray([new Uint8Array([1]), new Uint8Array([2])], new Binary()).data[0],
        } as never);
        expect(rowToJSON(withGeom.get(1), 'geometry')).toEqual({name: 'b', id: 2, score: 1.5});
    });

    it('converts nested structs', () => {
        const type = new Struct([new Field('n', new Int32()), new Field('s', new Utf8())]);
        const v = vectorFromArray([{n: 1, s: 'x'}], type);
        const t = makeTable({info: v.data[0]} as never);
        expect(rowToJSON(t.get(0), 'geometry')).toEqual({info: {n: 1, s: 'x'}});
    });
});
