/**
 * Clientside mirror of `dash_deckgl_map.layer_ops`, exposed as
 * `window.dash_deckgl_map.ops`.
 *
 * Use it in clientside callbacks for high-frequency controls (sliders, color
 * pickers): the Patch is applied in the browser with no server round-trip.
 *
 *   app.clientside_callback(
 *       "(v) => dash_deckgl_map.ops.update('dem', {opacity: v})",
 *       Output('map', 'layers'), Input('opacity', 'value'),
 *   )
 *
 * Several operations in one response:
 *
 *   "(n) => dash_deckgl_map.ops.patch().remove('old').add({id: 'new', ...}).build()"
 *
 * Every function returns a Dash Patch object ({__dash_patch_update,
 * operations}), the same wire format `dash.Patch` produces in Python.
 */

type Location = (string | number)[];

interface Operation {
    operation: 'Assign' | 'Delete';
    location: Location;
    params: Record<string, unknown>;
}

export interface DashPatch {
    __dash_patch_update: '__dash_patch_update';
    operations: Operation[];
}

const camel = (k: string) => k.replace(/_([a-z0-9])/g, (_m, c: string) => c.toUpperCase());

function checkId(id: unknown): string {
    if (typeof id !== 'string' || !id || /^\d+$/.test(id)) {
        throw new Error(`dash_deckgl_map.ops: invalid layer id ${JSON.stringify(id)}`);
    }
    return id;
}

export class LayerPatch {
    private operations: Operation[] = [];

    /** Add a layer (an object with `id` and `type`), or replace one. */
    add(layer: {id: string; [key: string]: unknown}): this {
        const id = checkId(layer && layer.id);
        this.operations.push({operation: 'Assign', location: [id], params: {value: layer}});
        return this;
    }

    /** Set fields of one layer; keys may be camelCase or snake_case. */
    update(id: string, props: Record<string, unknown>): this {
        checkId(id);
        for (const [key, value] of Object.entries(props || {})) {
            if (key === 'id' || key === 'type') {
                throw new Error(`dash_deckgl_map.ops: cannot update "${key}"`);
            }
            this.operations.push({
                operation: 'Assign',
                location: [id, camel(key)],
                params: {value},
            });
        }
        return this;
    }

    /** Remove fields of one layer (back to their defaults). */
    unset(id: string, keys: string[]): this {
        checkId(id);
        for (const key of keys) {
            this.operations.push({operation: 'Delete', location: [id, camel(key)], params: {}});
        }
        return this;
    }

    /** Remove a layer. */
    remove(id: string): this {
        this.operations.push({operation: 'Delete', location: [checkId(id)], params: {}});
        return this;
    }

    build(): DashPatch {
        return {__dash_patch_update: '__dash_patch_update', operations: [...this.operations]};
    }
}

export const ops = {
    /** Start a chainable patch: ops.patch().update(...).remove(...).build() */
    patch: () => new LayerPatch(),
    add: (layer: {id: string; [key: string]: unknown}) => new LayerPatch().add(layer).build(),
    update: (id: string, props: Record<string, unknown>) =>
        new LayerPatch().update(id, props).build(),
    unset: (id: string, keys: string[]) => new LayerPatch().unset(id, keys).build(),
    remove: (id: string) => new LayerPatch().remove(id).build(),
};
