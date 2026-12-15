/**
 * XYZ raster basemap drawn by deck.gl itself (TileLayer of BitmapLayers), so
 * the component needs no map library. `basemap` is a preset name or an XYZ
 * URL template. A MapLibre `basemapStyle` can be added later as a separate
 * prop without changing this one.
 */
import {TileLayer} from '@deck.gl/geo-layers';
import {BitmapLayer} from '@deck.gl/layers';

export interface BasemapPreset {
    url: string;
    attribution: string;
}

export const BASEMAPS: Record<string, BasemapPreset> = {
    // OSM's tile usage policy forbids heavy production use; fine for
    // development and low-traffic internal apps.
    osm: {
        url: 'https://tile.openstreetmap.org/{z}/{x}/{y}.png',
        attribution: '© OpenStreetMap contributors',
    },
    'esri-imagery': {
        url: 'https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}',
        attribution: 'Tiles © Esri',
    },
};

export const BASEMAP_LAYER_ID = '__basemap__';

export function resolveBasemap(
    basemap: string | null | undefined,
    attribution?: string | null
): BasemapPreset | null {
    if (!basemap) {
        return null;
    }
    const preset = BASEMAPS[basemap];
    if (preset) {
        return {url: preset.url, attribution: attribution ?? preset.attribution};
    }
    return {url: basemap, attribution: attribution ?? ''};
}

export function buildBasemap(url: string): TileLayer {
    return new TileLayer({
        id: BASEMAP_LAYER_ID,
        data: url,
        minZoom: 0,
        maxZoom: 19,
        tileSize: 256,
        pickable: false,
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
    });
}
