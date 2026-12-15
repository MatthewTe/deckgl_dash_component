/**
 * `mosaic`: many COGs drawn as one layer (e.g. STAC search results). Only
 * items whose bbox is in view are opened. An optional `style` applies to
 * every item (see ./rasterStyle.ts).
 */
import {COGLayer, COGSource, MosaicLayer} from '@developmentseed/deck.gl-geotiff';
import type {BaseLayerSpec, LayerType} from '../types';
import {absoluteUrl} from './common';
import {
    destroyStyledTile,
    makeStyledGetTileData,
    makeStyledRenderTile,
    selectedBands,
    validateStyle,
} from './rasterStyle';
import type {RasterStyle} from './rasterStyle';

export interface MosaicItemSpec {
    url: string;
    bbox: [number, number, number, number];
    id?: string;
    [key: string]: unknown;
}

export interface MosaicSpec extends BaseLayerSpec {
    type: 'mosaic';
    items: MosaicItemSpec[];
    style?: RasterStyle;
    maxRequests?: number;
}

interface MosaicSource {
    items: MosaicItemSpec[];
    getTileData: ReturnType<typeof makeStyledGetTileData> | null;
}

export const mosaic: LayerType<MosaicSpec> = {
    type: 'mosaic',
    validate: (spec) => {
        if (!Array.isArray(spec.items) || !spec.items.length) {
            throw new Error('"mosaic" layer requires a non-empty items list');
        }
        spec.items.forEach((item, i) => {
            if (
                !item ||
                typeof item.url !== 'string' ||
                !Array.isArray(item.bbox) ||
                item.bbox.length !== 4
            ) {
                throw new Error(`mosaic item ${i} requires url and bbox [w, s, e, n]`);
            }
        });
        validateStyle(spec.style);
    },
    sourceKey: (spec) =>
        JSON.stringify([spec.items, spec.style ? selectedBands(spec.style) : null]),
    makeSource: (spec): MosaicSource => ({
        items: spec.items.map((item) => ({...item, url: absoluteUrl(item.url)})),
        getTileData: spec.style ? makeStyledGetTileData(selectedBands(spec.style)) : null,
    }),
    build: (spec, source, base, ctx) => {
        const src = source as MosaicSource;
        const style = spec.style;
        const renderTile = style ? makeStyledRenderTile(style) : null;
        return new MosaicLayer({
            ...base,
            data: src.items,
            ...(spec.maxRequests ? {maxRequests: spec.maxRequests} : {}),
            getSource: (item: MosaicItemSpec, options: object) =>
                COGSource.open(item.url, options as never),
            renderSource: (
                _item: MosaicItemSpec,
                {source: cog, subLayerProps}: {source: unknown; subLayerProps: object}
            ) =>
                src.getTileData && renderTile
                    ? new COGLayer({
                          ...subLayerProps,
                          source: cog as never,
                          getTileData: src.getTileData as never,
                          renderTile: renderTile as never,
                          onTileUnload: destroyStyledTile as never,
                          updateTriggers: {renderTile: JSON.stringify(style)},
                      })
                    : new COGLayer({...subLayerProps, source: cog as never}),
            onViewportLoad: () => ctx.setStatus('ready'),
            onSourceError: (_item: unknown, info: {error?: unknown}) =>
                ctx.tileError(info && info.error),
        } as never);
    },
};
