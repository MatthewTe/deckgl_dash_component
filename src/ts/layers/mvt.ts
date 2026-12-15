/**
 * `mvt`: Mapbox Vector Tiles from an XYZ URL template. For vector data too
 * large for one GeoJSON file: the browser loads only the tiles in view.
 */
import {MVTLayer} from '@deck.gl/geo-layers';
import type {BaseLayerSpec, LayerType, RGBA} from '../types';
import {absoluteUrl, pick, requireString} from './common';

export interface MvtSpec extends BaseLayerSpec {
    type: 'mvt';
    url: string;
    minZoom?: number;
    maxZoom?: number;
    filled?: boolean;
    stroked?: boolean;
    fillColor?: RGBA;
    lineColor?: RGBA;
    lineWidthPixels?: number;
    pointRadiusPixels?: number;
    autoHighlight?: boolean;
    highlightColor?: RGBA;
    uniqueIdProperty?: string;
    maxRequests?: number;
}

export const mvt: LayerType<MvtSpec> = {
    type: 'mvt',
    validate: (spec) => {
        requireString(spec, 'url');
        if (!spec.url.includes('{z}')) {
            throw new Error('"mvt" layer url must be a template with {z}, {x}, {y}');
        }
    },
    sourceKey: (spec) => spec.url,
    makeSource: (spec) => absoluteUrl(spec.url),
    build: (spec, source, base, ctx) =>
        new MVTLayer({
            ...base,
            ...pick(spec, ['minZoom', 'maxZoom', 'maxRequests', 'uniqueIdProperty']),
            data: source as string,
            filled: spec.filled !== false,
            stroked: spec.stroked !== false,
            getFillColor: (spec.fillColor || [0, 120, 255, 80]) as never,
            getLineColor: (spec.lineColor || [0, 80, 200, 255]) as never,
            getLineWidth: spec.lineWidthPixels ?? 1,
            lineWidthUnits: 'pixels',
            getPointRadius: spec.pointRadiusPixels ?? 4,
            pointRadiusUnits: 'pixels',
            autoHighlight: spec.autoHighlight !== false,
            highlightColor: (spec.highlightColor || [255, 200, 0, 200]) as number[],
            onViewportLoad: () => ctx.setStatus('ready'),
            onTileError: (err: unknown) => ctx.tileError(err),
        }),
    sanitizePick: (info) => {
        const obj = info.object as {properties?: unknown} | undefined;
        return obj && obj.properties ? {properties: obj.properties} : {};
    },
};
