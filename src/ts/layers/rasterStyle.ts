/**
 * Declarative raster styling: `style = {band | bands, rescale, colormap,
 * colormapReversed, nodata}` -> a deck.gl-raster GPU render pipeline.
 *
 * Only band selection runs on the CPU (it decides which samples are uploaded),
 * so changing `band`/`bands` refetches tiles. `rescale`, `colormap`,
 * `colormapReversed` and `nodata` are shader uniforms: changing them redraws
 * loaded tiles without fetching anything.
 *
 * Tiles are uploaded as raw values in an rgba32float texture, so every
 * numeric data type (uint8 ... float64) works and `rescale`/`nodata` are in
 * data units. Pixels masked by the file (mask band or the file's nodata
 * value) are written as NaN and always discarded.
 */
import {
    COLORMAP_INDEX,
    Colormap,
    CreateTexture,
    LinearRescale,
    createColormapTexture,
    decodeColormapSprite,
} from '@developmentseed/deck.gl-raster/gpu-modules';
import type {RasterModule, RenderTileResult} from '@developmentseed/deck.gl-raster';
import type {Device, Texture} from '@luma.gl/core';
// Inlined by webpack as a data URL (16 KB), so no extra file to serve.
import spriteUrl from '@developmentseed/deck.gl-raster/gpu-modules/colormaps.png';

export interface RasterStyle {
    band?: number;
    bands?: [number, number, number];
    rescale?: [number, number];
    colormap?: string;
    colormapReversed?: boolean;
    nodata?: number;
}

export function validateStyle(style: RasterStyle | undefined, allowBands = true): void {
    if (!style) {
        return;
    }
    if (style.colormap !== undefined && !(style.colormap in COLORMAP_INDEX)) {
        throw new Error(`Unknown colormap "${style.colormap}"`);
    }
    if (style.bands !== undefined) {
        if (!allowBands) {
            throw new Error('"bands" is not supported by this layer type');
        }
        if (!Array.isArray(style.bands) || style.bands.length !== 3) {
            throw new Error('style.bands must be three 1-based band indices');
        }
    }
    if (style.rescale !== undefined) {
        const r = style.rescale;
        if (!Array.isArray(r) || r.length !== 2 || r[0] === r[1]) {
            throw new Error('style.rescale must be [min, max] with min != max');
        }
    }
}

/** 0-based band indices uploaded for a style (part of the source key). */
export function selectedBands(style: RasterStyle | undefined): number[] {
    if (style && style.bands) {
        return style.bands.map((b) => b - 1);
    }
    return [((style && style.band) || 1) - 1];
}

// ---------------------------------------------------------------------------
// Colormap sprite texture: decoded once, uploaded once per GPU device.
// ---------------------------------------------------------------------------
let spritePromise: Promise<ImageData> | null = null;
const colormapTextures = new WeakMap<Device, Texture>();
const colormapPending = new WeakMap<Device, Promise<Texture>>();

export function ensureColormapTexture(device: Device): Promise<Texture> {
    const ready = colormapTextures.get(device);
    if (ready) {
        return Promise.resolve(ready);
    }
    let pending = colormapPending.get(device);
    if (!pending) {
        spritePromise =
            spritePromise ||
            fetch(spriteUrl as unknown as string)
                .then((r) => r.arrayBuffer())
                .then((bytes) => decodeColormapSprite(bytes));
        pending = spritePromise.then((img) => {
            const tex = createColormapTexture(device, img);
            colormapTextures.set(device, tex);
            return tex;
        });
        colormapPending.set(device, pending);
    }
    return pending;
}

export function getColormapTexture(device: Device | undefined): Texture | undefined {
    return device ? colormapTextures.get(device) : undefined;
}

// ---------------------------------------------------------------------------
// Shader module: discard NaN (masked) pixels and the style's nodata value.
// ---------------------------------------------------------------------------
const NODATA_NAME = 'deckmapNodata';

export const DeckMapNodata = {
    name: NODATA_NAME,
    fs: `uniform ${NODATA_NAME}Uniforms {
  float value;
  float enabled;
} ${NODATA_NAME};
`,
    inject: {
        'fs:DECKGL_FILTER_COLOR': `
    if (isnan(color.r) || (${NODATA_NAME}.enabled > 0.5 && color.r == ${NODATA_NAME}.value)) {
      discard;
    }
    `,
    },
    uniformTypes: {value: 'f32', enabled: 'f32'},
    getUniforms: (props: {value?: number; enabled?: boolean}) => ({
        value: props.value ?? 0,
        enabled: props.enabled ? 1 : 0,
    }),
} as const;

/** Rescale/colormap/nodata modules, after the sampling module. */
export function styleModules(
    style: RasterStyle | undefined,
    device: Device | undefined,
    {defaultRescale}: {defaultRescale?: [number, number]} = {}
): RasterModule[] {
    const s = style || {};
    const modules: RasterModule[] = [
        {
            module: DeckMapNodata,
            props: {value: s.nodata ?? 0, enabled: s.nodata !== undefined && s.nodata !== null},
        } as RasterModule,
    ];
    const rescale = s.rescale || defaultRescale;
    if (rescale) {
        modules.push({
            module: LinearRescale,
            props: {rescaleMin: rescale[0], rescaleMax: rescale[1]},
        } as RasterModule);
    }
    if (s.colormap) {
        const tex = getColormapTexture(device);
        if (tex) {
            modules.push({
                module: Colormap,
                props: {
                    colormapTexture: tex,
                    colormapIndex: COLORMAP_INDEX[s.colormap as keyof typeof COLORMAP_INDEX],
                    reversed: Boolean(s.colormapReversed),
                },
            } as RasterModule);
        }
    }
    return modules;
}

// ---------------------------------------------------------------------------
// Styled COG tile pipeline (custom getTileData + renderTile for COGLayer).
// ---------------------------------------------------------------------------
type TypedArray = ArrayLike<number>;

interface FetchedTile {
    array: {
        width: number;
        height: number;
        count: number;
        mask: Uint8Array | null;
        nodata?: number | null;
        layout: 'pixel-interleaved' | 'band-separate';
        data?: TypedArray;
        bands?: TypedArray[];
    };
}

interface ImageLike {
    fetchTile: (
        x: number,
        y: number,
        opts: {boundless: boolean; pool?: unknown; signal?: AbortSignal}
    ) => Promise<FetchedTile>;
    nodata?: number | null;
}

export interface StyledTileData {
    texture: Texture;
    width: number;
    height: number;
    byteLength: number;
    device: Device;
    /** Full range of the integer data type, the default `rescale`. */
    range?: [number, number];
}

/** Value range of integer sample types; undefined for floats. */
export function dtypeRange(arr: unknown): [number, number] | undefined {
    if (arr instanceof Uint8Array || arr instanceof Uint8ClampedArray) return [0, 255];
    if (arr instanceof Uint16Array) return [0, 65535];
    if (arr instanceof Int8Array) return [-128, 127];
    if (arr instanceof Int16Array) return [-32768, 32767];
    if (arr instanceof Uint32Array) return [0, 4294967295];
    if (arr instanceof Int32Array) return [-2147483648, 2147483647];
    return undefined;
}

/** Pack the selected bands into RGBA float32, masked pixels as NaN. */
export function packBands(
    array: FetchedTile['array'],
    bands: number[],
    fileNodata: number | null | undefined
): Float32Array {
    const {width, height, count, mask} = array;
    const n = width * height;
    const out = new Float32Array(n * 4);
    for (const b of bands) {
        if (b < 0 || b >= count) {
            throw new Error(`band ${b + 1} out of range (file has ${count})`);
        }
    }
    const read: ((i: number) => number)[] = bands.map((b) => {
        if (array.layout === 'band-separate') {
            const src = (array.bands as TypedArray[])[b];
            return (i) => src[i];
        }
        const src = array.data as TypedArray;
        return (i) => src[i * count + b];
    });
    const single = bands.length === 1;
    const hasFileNodata = fileNodata !== null && fileNodata !== undefined;
    for (let i = 0; i < n; i++) {
        const o = i * 4;
        const v0 = read[0](i);
        let masked = (mask !== null && mask[i] === 0) || (hasFileNodata && v0 === fileNodata);
        if (single) {
            out[o] = out[o + 1] = out[o + 2] = v0;
        } else {
            out[o] = v0;
            out[o + 1] = read[1](i);
            out[o + 2] = read[2](i);
            if (hasFileNodata && !masked) {
                masked = out[o + 1] === fileNodata && out[o + 2] === fileNodata;
            }
        }
        out[o + 3] = 1;
        if (masked) {
            out[o] = NaN;
        }
    }
    return out;
}

export function makeStyledGetTileData(bands: number[]) {
    return async (
        image: ImageLike,
        opts: {device: Device; x: number; y: number; signal?: AbortSignal; pool?: unknown}
    ): Promise<StyledTileData> => {
        const {device, x, y, signal, pool} = opts;
        const [tile] = await Promise.all([
            image.fetchTile(x, y, {boundless: false, pool, signal}),
            ensureColormapTexture(device),
        ]);
        const {array} = tile;
        const fileNodata = array.nodata ?? image.nodata ?? null;
        const data = packBands(array, bands, fileNodata);
        const texture = device.createTexture({
            data,
            format: 'rgba32float',
            width: array.width,
            height: array.height,
            sampler: {minFilter: 'nearest', magFilter: 'nearest'},
        });
        const sample =
            array.layout === 'band-separate' ? (array.bands as TypedArray[])[0] : array.data;
        return {
            texture,
            width: array.width,
            height: array.height,
            byteLength: data.byteLength,
            device,
            range: dtypeRange(sample),
        };
    };
}

export function makeStyledRenderTile(style: RasterStyle | undefined) {
    return (data: StyledTileData | null): RenderTileResult | null => {
        if (!data) {
            return null;
        }
        return {
            renderPipeline: [
                {module: CreateTexture, props: {textureName: data.texture}} as RasterModule,
                ...styleModules(style, data.device, {defaultRescale: data.range}),
            ],
        };
    };
}

/** onTileUnload for layers using the styled pipeline: free the texture. */
export function destroyStyledTile(tile: {content?: StyledTileData | null}): void {
    const data = tile && tile.content;
    if (data && data.texture) {
        data.texture.destroy();
    }
}
