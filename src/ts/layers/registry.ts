/**
 * The closed set of layer types the component supports.
 *
 * Each type is one module exporting a `LayerType` (see ../types.ts). To add
 * one, follow .claude/skills/new-layer-type/SKILL.md.
 */
import type {LayerType} from '../types';
import {cog} from './cog';
import {geoarrowPath} from './geoarrowPath';
import {geoarrowPolygon} from './geoarrowPolygon';
import {geoarrowScatter} from './geoarrowScatter';
import {geoarrowSolidPolygon} from './geoarrowSolidPolygon';
import {geojson} from './geojson';
import {mosaic} from './mosaic';
import {multiCog} from './multiCog';
import {mvt} from './mvt';
import {scatter} from './scatter';
import {xyzRaster} from './xyzRaster';

export const REGISTRY: Record<string, LayerType> = Object.fromEntries(
    (
        [
            cog,
            multiCog,
            mosaic,
            geojson,
            mvt,
            scatter,
            xyzRaster,
            geoarrowScatter,
            geoarrowPath,
            geoarrowPolygon,
            geoarrowSolidPolygon,
        ] as LayerType[]
    ).map((t) => [t.type, t])
);
