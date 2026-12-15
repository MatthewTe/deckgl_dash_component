/**
 * Shared types. Layer specs are plain JSON written by Python (see
 * dash_deckgl_map/builders.py); the component never receives functions or
 * class instances from Dash.
 */
import type {Layer, PickingInfo} from '@deck.gl/core';

export type RGBA = [number, number, number] | [number, number, number, number];

/** Fields every layer spec may carry. */
export interface BaseLayerSpec {
    /** Layer type; selects the registry entry. */
    type: string;
    /** Optional, the dict key in `layers` is authoritative. */
    id?: string;
    opacity?: number;
    visible?: boolean;
    pickable?: boolean;
    /** Attribution text shown in the map's attribution box. */
    attribution?: string;
    /** Fly to the layer's bounds once they are known (raster types). */
    zoomToSource?: boolean;
    [key: string]: unknown;
}

export type LayerState = 'loading' | 'ready' | 'error';

export interface LayerStatus {
    state: LayerState;
    message?: string;
    /** Number of individual tiles that failed (tiled types only). */
    tileErrors?: number;
}

export type Bounds = [number, number, number, number]; // west, south, east, north

/** Hooks a layer type uses to report back to the component. */
export interface BuildContext {
    /** Report a status change for the layer being built. */
    setStatus: (state: LayerState, message?: string) => void;
    /** Count a failed tile without failing the whole layer. */
    tileError: (error: unknown) => void;
    /** Report geographic bounds once known (for `zoomToSource`). */
    setBounds: (bounds: Bounds) => void;
    /**
     * Ask for this layer to be built again with the same source, e.g. when
     * the source has loaded metadata the layer's props depend on.
     */
    rebuild: () => void;
    /** The deck's GPU device, once deck.gl has initialized. */
    getDevice: () => import('@luma.gl/core').Device | undefined;
}

/**
 * One entry of the layer registry. Adding a layer type means adding one
 * module that exports one of these (see src/ts/layers/registry.ts).
 */
export interface LayerType<S extends BaseLayerSpec = BaseLayerSpec> {
    type: string;
    /**
     * Identify the data a spec reads. When unchanged between renders the
     * cached source object is reused, so deck.gl does not reload the data.
     */
    sourceKey: (spec: S) => string;
    /** Create the (then cached) data object passed to the deck.gl layer. */
    makeSource: (spec: S) => unknown;
    /** Build the deck.gl layer. `base` carries id/opacity/visible/pickable. */
    build: (spec: S, source: unknown, base: CommonProps, ctx: BuildContext) => Layer;
    /**
     * Whether the layer is ready as soon as it is built (inline data, no
     * fetch). Otherwise the layer reports `ready` itself through ctx.
     */
    readyOnBuild?: (spec: S) => boolean;
    /** Extra plain-JSON fields for click/hover payloads. */
    sanitizePick?: (info: PickingInfo, spec: S) => Record<string, unknown>;
    /** Throw an Error with a readable message if the spec is invalid. */
    validate?: (spec: S) => void;
}

export interface CommonProps {
    id: string;
    opacity?: number;
    visible?: boolean;
    pickable: boolean;
}

export interface PickPayload {
    layerId: string | null;
    coordinate: [number, number];
    pixel: [number, number] | null;
    sourceLayerId?: string;
    tile?: {x: number; y: number; z: number};
    [key: string]: unknown;
}
