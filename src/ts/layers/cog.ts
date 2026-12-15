/**
 * `cog`: one Cloud-Optimized GeoTIFF rendered on the GPU by deck.gl-raster.
 *
 * The browser reads the COG header, then range-requests only the tiles and
 * overview level needed for the view, decoding them in Web Workers. Python
 * only ever sends the URL.
 *
 * Without `style`, deck.gl-raster's default pipeline interprets the file
 * (RGB, gray, palette; unsigned integers only). With `style`, the layer
 * uploads raw values and applies band selection, rescale, colormap and nodata
 * itself (see ./rasterStyle.ts), which works for every numeric data type.
 */
import {COGLayer} from '@developmentseed/deck.gl-geotiff';
import type {BaseLayerSpec, LayerType} from '../types';
import {absoluteUrl, pick, requireString, TILE_KEYS} from './common';
import {
    destroyStyledTile,
    makeStyledGetTileData,
    makeStyledRenderTile,
    selectedBands,
    validateStyle,
} from './rasterStyle';
import type {RasterStyle} from './rasterStyle';

export interface CogSpec extends BaseLayerSpec {
    type: 'cog';
    url: string;
    style?: RasterStyle;
}

interface GeographicBounds {
    west: number;
    south: number;
    east: number;
    north: number;
}

interface StyledSource {
    url: string;
    getTileData: ReturnType<typeof makeStyledGetTileData>;
}

export function boundsCallback(setBounds: (b: [number, number, number, number]) => void) {
    return (src: {geographicBounds?: GeographicBounds}) => {
        const b = src && src.geographicBounds;
        if (b) {
            setBounds([b.west, b.south, b.east, b.north]);
        }
    };
}

export const cog: LayerType<CogSpec> = {
    type: 'cog',
    validate: (spec) => {
        requireString(spec, 'url');
        validateStyle(spec.style);
    },
    // Band selection decides which samples are uploaded, so it is part of
    // the source; every other style field is a shader uniform.
    sourceKey: (spec) =>
        spec.style ? `styled:${spec.url}|${selectedBands(spec.style).join(',')}` : spec.url,
    makeSource: (spec): string | StyledSource =>
        spec.style
            ? {
                  url: absoluteUrl(spec.url),
                  // Stable per source: a new function would not refetch, but
                  // keeping it stable makes that independent of deck.gl.
                  getTileData: makeStyledGetTileData(selectedBands(spec.style)),
              }
            : absoluteUrl(spec.url),
    build: (spec, source, base, ctx) => {
        const common = {
            ...base,
            ...pick(spec, TILE_KEYS),
            onSourceLoad: boundsCallback(ctx.setBounds),
            onViewportLoad: () => ctx.setStatus('ready'),
            onTileError: (err: unknown) => ctx.tileError(err),
        };
        if (typeof source === 'string') {
            return new COGLayer({...common, source});
        }
        const styled = source as StyledSource;
        return new COGLayer({
            ...common,
            source: styled.url,
            getTileData: styled.getTileData as never,
            renderTile: makeStyledRenderTile(spec.style) as never,
            onTileUnload: destroyStyledTile as never,
            // Redraw loaded tiles with the new pipeline; nothing is fetched.
            updateTriggers: {renderTile: JSON.stringify(spec.style)},
        });
    },
    sanitizePick: () => ({}),
};
