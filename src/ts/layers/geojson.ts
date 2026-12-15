/**
 * `geojson`: vector features from a URL (fetched and parsed by the browser,
 * never passing through Python) or a small inline FeatureCollection.
 */
import {GeoJsonLayer} from '@deck.gl/layers';
import type {BaseLayerSpec, LayerType, RGBA} from '../types';
import {absoluteUrl} from './common';

export interface GeoJsonSpec extends BaseLayerSpec {
    type: 'geojson';
    url?: string;
    data?: Record<string, unknown>;
    filled?: boolean;
    stroked?: boolean;
    fillColor?: RGBA;
    lineColor?: RGBA;
    lineWidthPixels?: number;
    pointRadiusPixels?: number;
    autoHighlight?: boolean;
    highlightColor?: RGBA;
}

export const geojson: LayerType<GeoJsonSpec> = {
    type: 'geojson',
    validate: (spec) => {
        if (!spec.url === !spec.data) {
            throw new Error('"geojson" layer requires exactly one of "url" or "data"');
        }
    },
    // URL layers key on the URL. Inline layers key on the data itself, which
    // is fine for the small inline data this type is meant for.
    sourceKey: (spec) => (spec.url ? 'url:' + spec.url : 'data:' + JSON.stringify(spec.data)),
    makeSource: (spec) => (spec.url ? absoluteUrl(spec.url) : spec.data),
    readyOnBuild: (spec) => !spec.url,
    build: (spec, source, base, ctx) =>
        new GeoJsonLayer({
            ...base,
            data: source as string,
            filled: spec.filled !== false,
            stroked: spec.stroked !== false,
            getFillColor: spec.fillColor || [0, 120, 255, 80],
            getLineColor: spec.lineColor || [0, 80, 200, 255],
            getLineWidth: spec.lineWidthPixels ?? 2,
            lineWidthUnits: 'pixels',
            getPointRadius: spec.pointRadiusPixels ?? 6,
            pointRadiusUnits: 'pixels',
            pointType: 'circle',
            // Hover highlight on the GPU: no Dash round-trip.
            autoHighlight: spec.autoHighlight !== false,
            highlightColor: (spec.highlightColor || [255, 200, 0, 200]) as number[],
            onDataLoad: () => ctx.setStatus('ready'),
        }),
    sanitizePick: (info) => {
        const obj = info.object as {properties?: unknown; id?: unknown} | undefined;
        const out: Record<string, unknown> = {};
        if (obj && obj.properties) {
            out.properties = obj.properties;
        }
        if (obj && obj.id !== undefined) {
            out.featureId = obj.id;
        }
        return out;
    },
};
