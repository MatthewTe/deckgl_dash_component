import {describe, expect, it} from 'vitest';
import {ops} from '../../src/ts/ops';

describe('ops', () => {
    it('update produces Assign operations addressed by id, camelCased', () => {
        expect(ops.update('dem', {opacity: 0.5, line_color: [1, 2, 3]})).toEqual({
            __dash_patch_update: '__dash_patch_update',
            operations: [
                {operation: 'Assign', location: ['dem', 'opacity'], params: {value: 0.5}},
                {operation: 'Assign', location: ['dem', 'lineColor'], params: {value: [1, 2, 3]}},
            ],
        });
    });

    it('add and remove address the whole layer', () => {
        expect(ops.add({id: 'a', type: 'cog', url: 'u'}).operations).toEqual([
            {
                operation: 'Assign',
                location: ['a'],
                params: {value: {id: 'a', type: 'cog', url: 'u'}},
            },
        ]);
        expect(ops.remove('a').operations).toEqual([
            {operation: 'Delete', location: ['a'], params: {}},
        ]);
    });

    it('chains several operations', () => {
        const p = ops
            .patch()
            .remove('old')
            .update('dem', {visible: false})
            .unset('dem', ['style'])
            .build();
        expect(p.operations.map((o) => o.operation)).toEqual(['Delete', 'Assign', 'Delete']);
    });

    it('rejects invalid ids and id/type updates', () => {
        expect(() => ops.remove('12')).toThrow();
        expect(() => ops.update('a', {type: 'cog'})).toThrow();
    });
});
