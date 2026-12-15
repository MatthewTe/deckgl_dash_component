/**
 * `GeoArrowBatchesLayer`: draws a loaded GeoArrow source with one
 * deck.gl-geoarrow sublayer per record batch, resolving each accessor to a
 * constant or to the batch's Arrow column (handed to the GPU as-is).
 */
import {CompositeLayer} from '@deck.gl/core';
import type {
    DefaultProps,
    GetPickingInfoParams,
    Layer,
    LayersList,
    PickingInfo,
} from '@deck.gl/core';
import {
    GeoArrowPathLayer,
    GeoArrowPolygonLayer,
    GeoArrowScatterplotLayer,
    GeoArrowSolidPolygonLayer,
} from '@geoarrow/deck.gl-geoarrow';
import {DataType, Float64, makeData} from 'apache-arrow';
import type {Data, RecordBatch} from 'apache-arrow';
import type {GeoArrowSource} from './load';
import {rowToJSON} from './pick';

export type GeoArrowKind = 'scatter' | 'path' | 'polygon' | 'solid-polygon';

/** Spec field -> [deck.gl-geoarrow accessor prop, value kind]. */
export const ACCESSORS: Record<string, [string, 'color' | 'number']> = {
    fillColor: ['getFillColor', 'color'],
    lineColor: ['getLineColor', 'color'],
    color: ['getColor', 'color'],
    radius: ['getRadius', 'number'],
    lineWidth: ['getLineWidth', 'number'],
    width: ['getWidth', 'number'],
    elevation: ['getElevation', 'number'],
};

const LAYER_CLASSES = {
    scatter: GeoArrowScatterplotLayer,
    path: GeoArrowPathLayer,
    polygon: GeoArrowPolygonLayer,
    'solid-polygon': GeoArrowSolidPolygonLayer,
};

const GEOMETRY_PROP: Record<GeoArrowKind, string> = {
    scatter: 'getPosition',
    path: 'getPath',
    polygon: 'getPolygon',
    'solid-polygon': 'getPolygon',
};

// Self-hosted earcut worker (emitted next to the bundle, served by Dash), so
// polygon layers never fetch it from a CDN.
const EARCUT_WORKER_URL = new URL('@geoarrow/geoarrow-js/earcut.worker.min.js', import.meta.url)
    .href;

export interface GeoArrowBatchesProps {
    kind: GeoArrowKind;
    /** Spec accessor values: constant, or an Arrow column name. */
    accessors: Record<string, unknown>;
    /** Plain props for the sublayers (filled, stroked, units...). */
    layerProps: Record<string, unknown>;
}

function numericData(data: Data, name: string): Data {
    if (DataType.isFloat(data.type)) {
        return data;
    }
    if (DataType.isInt(data.type)) {
        const values = data.values as ArrayLike<number | bigint>;
        const out = new Float64Array(data.length);
        for (let i = 0; i < data.length; i++) {
            out[i] = Number(values[i]);
        }
        return makeData({type: new Float64(), length: data.length, data: out});
    }
    throw new Error(`column "${name}" must be numeric, got ${String(data.type)}`);
}

function colorData(data: Data, name: string): Data {
    const t = data.type;
    if (
        DataType.isFixedSizeList(t) &&
        (t.listSize === 3 || t.listSize === 4) &&
        DataType.isInt(t.children[0].type) &&
        t.children[0].type.bitWidth === 8 &&
        !t.children[0].type.isSigned
    ) {
        return data;
    }
    throw new Error(
        `color column "${name}" must be FixedSizeList<uint8>[3 or 4], got ${String(t)}`
    );
}

function resolveAccessor(batch: RecordBatch, field: string, value: unknown): unknown {
    if (typeof value !== 'string') {
        return value;
    }
    const child = batch.getChild(value);
    if (!child) {
        const names = batch.schema.fields.map((f) => f.name).join(', ');
        throw new Error(`${field}: column "${value}" not found (columns: ${names})`);
    }
    const data = child.data[0];
    return ACCESSORS[field][1] === 'color' ? colorData(data, value) : numericData(data, value);
}

const defaultProps: DefaultProps<GeoArrowBatchesProps> = {
    kind: 'scatter',
    accessors: {type: 'object', value: {}, compare: true} as never,
    layerProps: {type: 'object', value: {}, compare: true} as never,
};

export class GeoArrowBatchesLayer extends CompositeLayer<GeoArrowBatchesProps> {
    static layerName = 'GeoArrowBatchesLayer';
    static defaultProps = defaultProps;

    private source(): GeoArrowSource | null {
        const data = this.props.data as unknown;
        return data && typeof data === 'object' && 'batches' in (data as object)
            ? (data as GeoArrowSource)
            : null;
    }

    renderLayers(): LayersList {
        const src = this.source();
        if (!src) {
            return [];
        }
        const {kind, accessors, layerProps} = this.props;
        const LayerClass = LAYER_CLASSES[kind] as unknown as new (props: object) => Layer;
        const polygon = kind === 'polygon' || kind === 'solid-polygon';
        return src.batches.map((batch, i) => {
            const resolved: Record<string, unknown> = {};
            for (const [field, value] of Object.entries(accessors)) {
                if (value !== undefined && value !== null && ACCESSORS[field]) {
                    resolved[ACCESSORS[field][0]] = resolveAccessor(batch, field, value);
                }
            }
            return new LayerClass({
                ...this.getSubLayerProps({id: `batch-${i}`}),
                ...layerProps,
                ...resolved,
                ...(polygon ? {earcutWorkerUrl: EARCUT_WORKER_URL} : {}),
                data: batch,
                [GEOMETRY_PROP[kind]]: src.geometry[i],
            });
        });
    }

    getPickingInfo({info, sourceLayer}: GetPickingInfoParams): PickingInfo {
        const src = this.source();
        if (!src || !info.picked) {
            return info;
        }
        // Which batch: walk up from the picked sublayer to our direct child.
        let child: Layer | null = sourceLayer as Layer | null;
        while (child && child.parent && child.parent !== (this as unknown as Layer)) {
            child = child.parent as Layer;
        }
        const match = child && /-batch-(\d+)$/.exec(child.id);
        const b = match ? Number(match[1]) : 0;
        let offset = 0;
        for (let k = 0; k < b; k++) {
            offset += src.batches[k].numRows;
        }
        return {
            ...info,
            index: info.index + offset,
            object: info.object ? rowToJSON(info.object, src.geometryColumn) : info.object,
        };
    }
}
