/**
 * `scatter`: points as circles, from inline data or a JSON URL. Data is
 * columnar ({lon: [...], lat: [...], other: [...]}, compact on the wire) or
 * a list of records; both become records in the browser.
 */
import {ScatterplotLayer} from '@deck.gl/layers';
import type {BaseLayerSpec, LayerType, RGBA} from '../types';
import {absoluteUrl} from './common';

type Row = Record<string, unknown>;

export interface ScatterSpec extends BaseLayerSpec {
    type: 'scatter';
    url?: string;
    data?: Record<string, unknown[]> | Row[];
    lonField?: string;
    latField?: string;
    fillColor?: RGBA;
    lineColor?: RGBA;
    highlightColor?: RGBA;
    radiusPixels?: number;
    lineWidthPixels?: number;
    stroked?: boolean;
    autoHighlight?: boolean;
}

/** Columnar or record data -> records. */
export function toRecords(data: unknown): Row[] {
    if (Array.isArray(data)) {
        return data as Row[];
    }
    if (data && typeof data === 'object') {
        const cols = data as Record<string, unknown[]>;
        const keys = Object.keys(cols);
        const n = keys.length ? cols[keys[0]].length : 0;
        const rows: Row[] = new Array(n);
        for (let i = 0; i < n; i++) {
            const row: Row = {};
            for (const k of keys) {
                row[k] = cols[k][i];
            }
            rows[i] = row;
        }
        return rows;
    }
    return [];
}

export const scatter: LayerType<ScatterSpec> = {
    type: 'scatter',
    validate: (spec) => {
        if (!spec.url === !spec.data) {
            throw new Error('"scatter" layer requires exactly one of "url" or "data"');
        }
    },
    sourceKey: (spec) => (spec.url ? 'url:' + spec.url : 'data:' + JSON.stringify(spec.data)),
    // Inline data is converted once per source, not on every style change.
    makeSource: (spec) => (spec.url ? absoluteUrl(spec.url) : toRecords(spec.data)),
    readyOnBuild: (spec) => !spec.url,
    build: (spec, source, base, ctx) => {
        const lon = spec.lonField || 'lon';
        const lat = spec.latField || 'lat';
        return new ScatterplotLayer<Row>({
            ...base,
            data: source as Row[],
            dataTransform: (typeof source === 'string' ? toRecords : undefined) as never,
            getPosition: (d: Row) => [d[lon] as number, d[lat] as number],
            radiusUnits: 'pixels',
            getRadius: spec.radiusPixels ?? 5,
            stroked: Boolean(spec.stroked),
            lineWidthUnits: 'pixels',
            getLineWidth: spec.lineWidthPixels ?? 1,
            getFillColor: (spec.fillColor || [255, 140, 0, 220]) as never,
            getLineColor: (spec.lineColor || [0, 0, 0, 255]) as never,
            autoHighlight: spec.autoHighlight !== false,
            highlightColor: (spec.highlightColor || [255, 255, 0, 220]) as number[],
            onDataLoad: () => ctx.setStatus('ready'),
        });
    },
    sanitizePick: (info) => {
        const obj = info.object as Row | undefined;
        return obj ? {properties: obj, index: info.index} : {};
    },
};
