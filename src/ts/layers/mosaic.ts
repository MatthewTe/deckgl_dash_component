/**
 * `mosaic`: many COGs drawn as one layer. Items come from exactly one of:
 * inline `items`, a STAC ItemCollection URL (`stacUrl`), or a GDAL VRT URL
 * (`vrtUrl`); see ./mosaicItems.ts. Only items whose bbox is in view (and
 * inside `extent`, if set) are opened. An optional `style` applies to every
 * item (see ./rasterStyle.ts).
 */
import {COGLayer, COGSource, MosaicLayer, parseVRT} from '@developmentseed/deck.gl-geotiff';
import {PerOriginSemaphore} from '@developmentseed/geotiff';
import type {BaseLayerSpec, BuildContext, LayerType} from '../types';
import {absoluteUrl, pick} from './common';
import {loadStacItems, loadVrtItems, unionBbox, withIds} from './mosaicItems';
import type {MosaicItemSpec} from './mosaicItems';
import {
    destroyStyledTile,
    makeStyledGetTileData,
    makeStyledRenderTile,
    selectedBands,
    validateStyle,
} from './rasterStyle';
import type {RasterStyle} from './rasterStyle';

export type {MosaicItemSpec};

export interface MosaicSpec extends BaseLayerSpec {
    type: 'mosaic';
    items?: MosaicItemSpec[];
    stacUrl?: string;
    stacAsset?: string;
    stacMaxItems?: number;
    vrtUrl?: string;
    extent?: [number, number, number, number];
    minZoom?: number;
    maxZoom?: number;
    maxCacheSize?: number;
    maxRequests?: number;
    concurrency?: number;
    style?: RasterStyle;
}

interface MosaicSource {
    items: Promise<MosaicItemSpec[]>;
    getTileData: ReturnType<typeof makeStyledGetTileData> | null;
    limiter: PerOriginSemaphore | null;
}

const SOURCES = ['items', 'stacUrl', 'vrtUrl'] as const;
const PASS_THROUGH = ['extent', 'minZoom', 'maxZoom', 'maxCacheSize', 'maxRequests'];

function positiveInt(spec: MosaicSpec, key: keyof MosaicSpec): void {
    const v = spec[key];
    if (v !== undefined && v !== null && !(Number.isInteger(v) && (v as number) > 0)) {
        throw new Error(`mosaic ${String(key)} must be a positive integer`);
    }
}

function loadItems(spec: MosaicSpec): Promise<MosaicItemSpec[]> {
    if (spec.stacUrl) {
        return loadStacItems(
            absoluteUrl(spec.stacUrl),
            spec.stacAsset || 'visual',
            spec.stacMaxItems || 500
        ).then(withIds);
    }
    if (spec.vrtUrl) {
        return loadVrtItems(absoluteUrl(spec.vrtUrl), parseVRT as never).then(withIds);
    }
    return Promise.resolve(
        withIds((spec.items || []).map((item) => ({...item, url: absoluteUrl(item.url)})))
    );
}

// Item-list outcomes are reported once per source object, not per build.
const watched = new WeakSet<MosaicSource>();

function watchItems(src: MosaicSource, ctx: BuildContext): void {
    if (watched.has(src)) {
        return;
    }
    watched.add(src);
    src.items.then(
        (items) => {
            if (!items.length) {
                ctx.setStatus('ready');
                return;
            }
            const bounds = unionBbox(items);
            if (bounds) {
                ctx.setBounds(bounds);
            }
        },
        (err: unknown) => {
            const msg = err instanceof Error ? err.message : String(err);
            console.error('DeckMap: mosaic items failed to load', err);
            ctx.setStatus('error', `mosaic items: ${msg}`);
        }
    );
}

export const mosaic: LayerType<MosaicSpec> = {
    type: 'mosaic',
    validate: (spec) => {
        const given = SOURCES.filter((k) => spec[k] !== undefined && spec[k] !== null);
        if (given.length !== 1) {
            throw new Error('"mosaic" layer requires exactly one of items, stacUrl or vrtUrl');
        }
        if (spec.items !== undefined) {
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
        }
        for (const k of ['stacUrl', 'vrtUrl'] as const) {
            if (spec[k] !== undefined && typeof spec[k] !== 'string') {
                throw new Error(`mosaic ${k} must be a string`);
            }
        }
        if (
            spec.extent !== undefined &&
            spec.extent !== null &&
            !(
                Array.isArray(spec.extent) &&
                spec.extent.length === 4 &&
                spec.extent.every(Number.isFinite)
            )
        ) {
            throw new Error('mosaic extent must be [west, south, east, north]');
        }
        positiveInt(spec, 'concurrency');
        positiveInt(spec, 'stacMaxItems');
        validateStyle(spec.style);
    },
    sourceKey: (spec) =>
        JSON.stringify([
            spec.items ?? null,
            spec.stacUrl ?? null,
            spec.stacAsset ?? null,
            spec.stacMaxItems ?? null,
            spec.vrtUrl ?? null,
            spec.concurrency ?? null,
            spec.style ? selectedBands(spec.style) : null,
        ]),
    makeSource: (spec): MosaicSource => {
        const items = loadItems(spec);
        // Errors are reported through watchItems; keep this from being unhandled.
        items.catch(() => undefined);
        return {
            items,
            getTileData: spec.style ? makeStyledGetTileData(selectedBands(spec.style)) : null,
            limiter: spec.concurrency
                ? new PerOriginSemaphore({maxRequests: spec.concurrency})
                : null,
        };
    },
    build: (spec, source, base, ctx) => {
        const src = source as MosaicSource;
        watchItems(src, ctx);
        const style = spec.style;
        const renderTile = style ? makeStyledRenderTile(style) : null;
        return new MosaicLayer({
            ...base,
            ...pick(spec, PASS_THROUGH),
            data: src.items,
            ...(src.limiter ? {concurrencyLimiter: src.limiter} : {}),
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
