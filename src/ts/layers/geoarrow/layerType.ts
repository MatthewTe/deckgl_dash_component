/**
 * Shared `LayerType` for the `geoarrow-*` types: vector data from an Arrow
 * IPC or GeoParquet URL, drawn by deck.gl-geoarrow. The source is the loaded
 * table (url, format, geometry column, geometry family); accessors, colors and
 * other drawing props apply to it without refetching or re-decoding.
 */
import type {BaseLayerSpec, BuildContext, LayerType, RGBA} from '../../types';
import {absoluteUrl, isColor} from '../common';
import {ACCESSORS, GeoArrowBatchesLayer} from './arrowLayer';
import type {GeoArrowKind} from './arrowLayer';
import {loadGeoArrow} from './load';
import type {GeoArrowFormat, GeoArrowSource} from './load';
import type {GeometryFamily} from './wkb';

export interface GeoArrowSpec extends BaseLayerSpec {
    url: string;
    format?: GeoArrowFormat;
    geometryColumn?: string;
    fillColor?: RGBA | string;
    lineColor?: RGBA | string;
    color?: RGBA | string;
    radius?: number | string;
    lineWidth?: number | string;
    width?: number | string;
    elevation?: number | string;
    filled?: boolean;
    stroked?: boolean;
    extruded?: boolean;
    wireframe?: boolean;
    autoHighlight?: boolean;
    highlightColor?: RGBA;
}

interface Source {
    data: Promise<GeoArrowSource>;
}

const FAMILY: Record<GeoArrowKind, GeometryFamily> = {
    scatter: 'point',
    path: 'line',
    polygon: 'polygon',
    'solid-polygon': 'polygon',
};

/** Per kind: which accessors it takes, defaults, and fixed sublayer props. */
const KINDS: Record<
    GeoArrowKind,
    {accessors: string[]; defaults: Record<string, unknown>; fixed: Record<string, unknown>}
> = {
    scatter: {
        accessors: ['fillColor', 'lineColor', 'radius', 'lineWidth'],
        defaults: {
            fillColor: [0, 120, 255, 200],
            lineColor: [0, 60, 160, 255],
            radius: 5,
            lineWidth: 1,
        },
        fixed: {radiusUnits: 'pixels', lineWidthUnits: 'pixels'},
    },
    path: {
        accessors: ['color', 'width'],
        defaults: {color: [0, 80, 200, 255], width: 2},
        fixed: {widthUnits: 'pixels'},
    },
    polygon: {
        accessors: ['fillColor', 'lineColor', 'lineWidth', 'elevation'],
        defaults: {fillColor: [0, 120, 255, 80], lineColor: [0, 80, 200, 255], lineWidth: 1},
        fixed: {lineWidthUnits: 'pixels'},
    },
    'solid-polygon': {
        accessors: ['fillColor', 'lineColor', 'elevation'],
        defaults: {fillColor: [0, 120, 255, 80], lineColor: [0, 80, 200, 255]},
        fixed: {},
    },
};

const FLAGS: Record<GeoArrowKind, string[]> = {
    scatter: ['filled', 'stroked'],
    path: [],
    polygon: ['filled', 'stroked', 'extruded'],
    'solid-polygon': ['extruded', 'wireframe'],
};

// Load outcomes are reported once per source object, not per build.
const watched = new WeakSet<Source>();

function watch(src: Source, ctx: BuildContext): void {
    if (watched.has(src)) {
        return;
    }
    watched.add(src);
    src.data.then(
        () => ctx.setStatus('ready'),
        (err: unknown) => {
            const msg = err instanceof Error ? err.message : String(err);
            console.error('DeckMap: GeoArrow data failed to load', err);
            ctx.setStatus('error', msg);
        }
    );
}

export function geoarrowLayerType(kind: GeoArrowKind): LayerType<GeoArrowSpec> {
    const type = `geoarrow-${kind}`;
    const {accessors, defaults, fixed} = KINDS[kind];
    return {
        type,
        validate: (spec) => {
            if (typeof spec.url !== 'string' || !spec.url) {
                throw new Error(`"${type}" layer requires a non-empty string "url"`);
            }
            if (spec.format !== undefined && !['auto', 'arrow', 'parquet'].includes(spec.format)) {
                throw new Error(`"${type}" format must be "auto", "arrow" or "parquet"`);
            }
            for (const field of accessors) {
                const v = spec[field];
                if (v === undefined || v === null || (typeof v === 'string' && v)) {
                    continue;
                }
                const ok = ACCESSORS[field][1] === 'color' ? isColor(v) : typeof v === 'number';
                if (!ok) {
                    throw new Error(
                        `"${type}" ${field} must be a ${ACCESSORS[field][1]} or a column name`
                    );
                }
            }
        },
        sourceKey: (spec) =>
            JSON.stringify([spec.url, spec.format ?? 'auto', spec.geometryColumn ?? null]),
        makeSource: (spec): Source => {
            const data = loadGeoArrow(absoluteUrl(spec.url), {
                format: spec.format,
                geometryColumn: spec.geometryColumn,
                family: FAMILY[kind],
            });
            data.catch(() => undefined); // reported by watch()
            return {data};
        },
        build: (spec, source, base, ctx) => {
            const src = source as Source;
            watch(src, ctx);
            const values: Record<string, unknown> = {};
            for (const field of accessors) {
                values[field] = spec[field] ?? defaults[field];
            }
            const layerProps: Record<string, unknown> = {...fixed};
            for (const flag of FLAGS[kind]) {
                if (typeof spec[flag] === 'boolean') {
                    layerProps[flag] = spec[flag];
                }
            }
            return new GeoArrowBatchesLayer({
                ...base,
                data: src.data as never,
                kind,
                accessors: values,
                layerProps,
                autoHighlight: spec.autoHighlight !== false,
                highlightColor: (spec.highlightColor || [255, 200, 0, 200]) as number[],
            } as never);
        },
        sanitizePick: (info) => {
            const out: Record<string, unknown> = {};
            if (info.object && typeof info.object === 'object') {
                out.properties = info.object;
            }
            if (typeof info.index === 'number' && info.index >= 0) {
                out.index = info.index;
            }
            return out;
        },
    };
}
