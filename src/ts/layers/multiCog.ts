/**
 * `multi-cog`: one scene stored as one COG per band (e.g. Sentinel-2 band
 * files), composited on the GPU. `composite` maps band names to r/g/b(/a);
 * `style` adds rescale, nodata and (single band) colormap.
 *
 * deck.gl-raster normalizes uint8/uint16 bands to 0-1 before the pipeline
 * runs, while users give `rescale`/`nodata` in data units. The data type is
 * only known once the files' headers load, so the layer rebuilds itself
 * then (same source, nothing refetched) with correctly scaled uniforms.
 */
import {MultiCOGLayer} from '@developmentseed/deck.gl-geotiff';
import type {BaseLayerSpec, LayerType} from '../types';
import {absoluteUrl, pick, TILE_KEYS} from './common';
import {boundsCallback} from './cog';
import {
    ensureColormapTexture,
    getColormapTexture,
    styleModules,
    validateStyle,
} from './rasterStyle';
import type {RasterStyle} from './rasterStyle';

export interface MultiCogSpec extends BaseLayerSpec {
    type: 'multi-cog';
    urls: Record<string, string>;
    composite: {r: string; g?: string; b?: string; a?: string};
    style?: RasterStyle;
    resampling?: 'linear' | 'nearest';
}

interface MultiSource {
    urls: Record<string, string>;
    /** Divisor from data units to the units the GPU pipeline sees. */
    scale: number | null;
}

interface OpenedMulti {
    geotiffs?: Map<
        string,
        {cachedPrimaryImageTags?: {bitsPerSample?: number[]; sampleFormat?: number[]}}
    >;
    geographicBounds?: {west: number; south: number; east: number; north: number};
}

/** uint8 -> 255, uint16 -> 65535, anything else -> 1 (raw values). */
export function unitScale(src: OpenedMulti): number {
    const first = src.geotiffs && src.geotiffs.values().next().value;
    const tags = first && first.cachedPrimaryImageTags;
    const bits = tags && tags.bitsPerSample ? tags.bitsPerSample[0] : 0;
    const fmt = tags && tags.sampleFormat ? tags.sampleFormat[0] : 1;
    if (fmt === 1 && (bits === 8 || bits === 16)) {
        return 2 ** bits - 1;
    }
    return 1;
}

function scaledStyle(style: RasterStyle | undefined, scale: number): RasterStyle | undefined {
    if (!style) {
        return style;
    }
    return {
        ...style,
        ...(style.rescale ? {rescale: [style.rescale[0] / scale, style.rescale[1] / scale]} : {}),
        ...(typeof style.nodata === 'number' ? {nodata: style.nodata / scale} : {}),
    };
}

export const multiCog: LayerType<MultiCogSpec> = {
    type: 'multi-cog',
    validate: (spec) => {
        if (!spec.urls || typeof spec.urls !== 'object' || !Object.keys(spec.urls).length) {
            throw new Error('"multi-cog" layer requires urls: {band: url}');
        }
        if (!spec.composite || !spec.composite.r) {
            throw new Error('"multi-cog" layer requires composite with at least "r"');
        }
        for (const band of Object.values(spec.composite)) {
            if (band && !(band in spec.urls)) {
                throw new Error(`composite references unknown band "${band}"`);
            }
        }
        validateStyle(spec.style, false);
    },
    sourceKey: (spec) => JSON.stringify(spec.urls),
    makeSource: (spec): MultiSource => ({
        urls: Object.fromEntries(Object.entries(spec.urls).map(([k, v]) => [k, absoluteUrl(v)])),
        scale: null,
    }),
    build: (spec, source, base, ctx) => {
        const src = source as MultiSource;
        const style = spec.style;
        const device = ctx.getDevice();
        if (style && style.colormap && device && !getColormapTexture(device)) {
            ensureColormapTexture(device).then(() => ctx.rebuild());
        }
        // Until the header is read the scale is unknown: draw nothing styled
        // incorrectly, the rebuild below follows within one header fetch.
        const pipeline =
            style && src.scale !== null
                ? styleModules(scaledStyle(style, src.scale), device).filter(
                      // An unset nodata module is a no-op; keep the pipeline short.
                      (m) =>
                          (m.module as {name: string}).name !== 'deckmapNodata' ||
                          style.nodata !== undefined
                  )
                : undefined;
        return new MultiCOGLayer({
            ...base,
            ...pick(spec, TILE_KEYS),
            source: src.urls,
            composite: spec.composite,
            ...(spec.resampling ? {resampling: spec.resampling} : {}),
            ...(pipeline ? {renderPipeline: pipeline} : {}),
            visible: base.visible !== false && (!style || src.scale !== null),
            onSourceLoad: (opened: OpenedMulti) => {
                boundsCallback(ctx.setBounds)(opened);
                const scale = unitScale(opened);
                if (src.scale !== scale) {
                    src.scale = scale;
                    if (style) {
                        ctx.rebuild();
                    }
                }
            },
            onViewportLoad: () => ctx.setStatus('ready'),
            onTileError: (err: unknown) => ctx.tileError(err),
            updateTriggers: {renderTile: JSON.stringify([style, src.scale])},
        } as never);
    },
};
