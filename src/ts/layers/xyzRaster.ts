/**
 * `xyz-raster`: a tiled raster overlay (PNG/JPEG/WebP) from an XYZ URL
 * template, e.g. a tile server rendering analysis results.
 */
import {TileLayer} from '@deck.gl/geo-layers';
import {BitmapLayer} from '@deck.gl/layers';
import type {BaseLayerSpec, LayerType} from '../types';
import {absoluteUrl, pick, requireString} from './common';

export interface XyzRasterSpec extends BaseLayerSpec {
    type: 'xyz-raster';
    url: string;
    tileSize?: number;
    minZoom?: number;
    maxZoom?: number;
    maxRequests?: number;
}

export const xyzRaster: LayerType<XyzRasterSpec> = {
    type: 'xyz-raster',
    validate: (spec) => {
        requireString(spec, 'url');
        if (!spec.url.includes('{z}')) {
            throw new Error('"xyz-raster" layer url must be a template with {z}, {x}, {y}');
        }
    },
    sourceKey: (spec) => spec.url,
    makeSource: (spec) => absoluteUrl(spec.url),
    build: (spec, source, base, ctx) =>
        new TileLayer({
            ...base,
            ...pick(spec, ['minZoom', 'maxZoom', 'maxRequests']),
            data: source as string,
            tileSize: spec.tileSize || 256,
            onViewportLoad: () => ctx.setStatus('ready'),
            onTileError: (err: unknown) => ctx.tileError(err),
            renderSubLayers: (props) => {
                const {west, south, east, north} = props.tile.bbox as {
                    west: number;
                    south: number;
                    east: number;
                    north: number;
                };
                return new BitmapLayer(props, {
                    data: undefined,
                    image: props.data,
                    bounds: [west, south, east, north],
                });
            },
        }),
};
