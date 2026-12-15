/**
 * Load a GeoArrow source: fetch Arrow IPC or GeoParquet, find the geometry
 * column, and produce native GeoArrow geometry per record batch (decoding WKB
 * when needed). Runs once per source (see the `geoarrow-*` layer types).
 */
import {DataType, tableFromIPC} from 'apache-arrow';
import type {Data, Field, RecordBatch, Table} from 'apache-arrow';
import {binaryRows, decodeWkb} from './wkb';
import type {GeometryFamily} from './wkb';

export type GeoArrowFormat = 'auto' | 'arrow' | 'parquet';

export interface GeoArrowSource {
    table: Table;
    batches: RecordBatch[];
    geometryColumn: string;
    /** Native GeoArrow geometry, one Data per entry of `batches`. */
    geometry: Data[];
    encoding: 'native' | 'wkb';
}

const WKB_EXTENSIONS = ['geoarrow.wkb', 'ogc.wkb'];
const WKB_NAMES = ['geometry', 'geom', 'wkb_geometry', 'the_geom'];
// Accepted List nesting depth of native geometry, per layer family.
const DEPTHS: Record<GeometryFamily, number[]> = {point: [0, 1], line: [1, 2], polygon: [2, 3]};
const EXTENSIONS: Record<GeometryFamily, string[]> = {
    point: ['geoarrow.point', 'geoarrow.multipoint'],
    line: ['geoarrow.linestring', 'geoarrow.multilinestring'],
    polygon: ['geoarrow.polygon', 'geoarrow.multipolygon'],
};

let parquetModule: Promise<typeof import('parquet-wasm/esm')> | null = null;

/** parquet-wasm, loaded (and its .wasm fetched) on first use only. */
function parquetWasm() {
    if (!parquetModule) {
        parquetModule = import('parquet-wasm/esm').then(async (m) => {
            await m.default();
            return m;
        });
        parquetModule.catch(() => {
            parquetModule = null;
        });
    }
    return parquetModule;
}

function extensionName(field: Field): string | undefined {
    return field.metadata.get('ARROW:extension:name');
}

function isBinary(type: DataType): boolean {
    return DataType.isBinary(type) || DataType.isLargeBinary(type);
}

function listDepth(type: DataType): number {
    let depth = 0;
    let t = type;
    while (DataType.isList(t)) {
        depth += 1;
        t = t.children[0].type;
    }
    return depth;
}

interface GeoMetadata {
    primary_column?: string;
    columns?: Record<string, {encoding?: string}>;
}

function geoMetadata(table: Table): GeoMetadata | null {
    const raw = table.schema.metadata.get('geo');
    if (!raw) {
        return null;
    }
    try {
        return JSON.parse(raw) as GeoMetadata;
    } catch {
        return null;
    }
}

function findGeometryField(
    table: Table,
    wanted: string | undefined,
    geo: GeoMetadata | null
): Field {
    const fields = table.schema.fields;
    const names = fields.map((f) => f.name);
    const byName = (n: string) => fields.find((f) => f.name === n);
    if (wanted) {
        const f = byName(wanted);
        if (!f) {
            throw new Error(`geometry column "${wanted}" not found (columns: ${names.join(', ')})`);
        }
        return f;
    }
    const ext = fields.find((f) => {
        const e = extensionName(f);
        return e && (e.startsWith('geoarrow.') || WKB_EXTENSIONS.includes(e));
    });
    if (ext) {
        return ext;
    }
    if (geo && geo.primary_column && byName(geo.primary_column)) {
        return byName(geo.primary_column)!;
    }
    const wkb = fields.find((f) => WKB_NAMES.includes(f.name) && isBinary(f.type));
    if (wkb) {
        return wkb;
    }
    throw new Error(`no geometry column found (columns: ${names.join(', ')}); set geometry_column`);
}

async function readTable(bytes: Uint8Array, format: GeoArrowFormat): Promise<Table> {
    const magic = String.fromCharCode(...bytes.subarray(0, 4));
    const parquet = format === 'parquet' || (format !== 'arrow' && magic === 'PAR1');
    if (parquet) {
        const m = await parquetWasm();
        return tableFromIPC(m.readParquet(bytes).intoIPCStream());
    }
    try {
        return tableFromIPC(bytes);
    } catch (err) {
        const msg = err instanceof Error ? err.message : String(err);
        if (/compress|codec/i.test(msg)) {
            throw new Error(
                'compressed Arrow IPC buffers are not supported; write the file uncompressed ' +
                    '(HTTP gzip/brotli content-encoding is fine)'
            );
        }
        throw err;
    }
}

export async function loadGeoArrow(
    url: string,
    options: {format?: GeoArrowFormat; geometryColumn?: string; family: GeometryFamily},
    fetchFn: (u: string) => Promise<Response> = (u) => fetch(u)
): Promise<GeoArrowSource> {
    const {family} = options;
    const res = await fetchFn(url);
    if (!res.ok) {
        throw new Error(`HTTP ${res.status} for ${url}`);
    }
    const bytes = new Uint8Array(await res.arrayBuffer());
    const table = await readTable(bytes, options.format || 'auto');
    const geo = geoMetadata(table);
    const field = findGeometryField(table, options.geometryColumn, geo);
    const ext = extensionName(field);
    const geoEncoding = geo && geo.columns && geo.columns[field.name]?.encoding;
    const wkb =
        (ext && WKB_EXTENSIONS.includes(ext)) ||
        (geoEncoding && geoEncoding.toUpperCase() === 'WKB') ||
        isBinary(field.type);

    if (!wkb) {
        if (ext && ext.startsWith('geoarrow.') && !EXTENSIONS[family].includes(ext)) {
            throw new Error(
                `geometry column "${field.name}" is ${ext}, which a ${family} layer can't draw`
            );
        }
        const depth = listDepth(field.type);
        if (!DEPTHS[family].includes(depth)) {
            throw new Error(
                `geometry column "${field.name}" (${String(field.type)}) is not ${family} geometry`
            );
        }
    }

    const batches = table.batches.filter((b) => b.numRows > 0);
    const geometry = batches.map((batch, i) => {
        const data = batch.getChild(field.name)!.data[0];
        if (!wkb) {
            return data;
        }
        try {
            return decodeWkb(binaryRows(data as never), family).data;
        } catch (err) {
            const msg = err instanceof Error ? err.message : String(err);
            throw new Error(`WKB geometry in batch ${i}: ${msg}`);
        }
    });
    return {table, batches, geometryColumn: field.name, geometry, encoding: wkb ? 'wkb' : 'native'};
}
