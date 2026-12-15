/**
 * Item lists for the `mosaic` layer: inline, from a STAC ItemCollection URL,
 * or from a GDAL VRT URL. Fetched by the browser, so large item lists never
 * pass through Dash.
 */
import type {Bounds} from '../types';

export interface MosaicItemSpec {
    url: string;
    bbox: [number, number, number, number];
    id?: string;
    [key: string]: unknown;
}

type Fetch = (url: string) => Promise<Response>;

interface StacLink {
    rel?: string;
    href?: string;
    method?: string;
}

interface StacFeature {
    id?: unknown;
    bbox?: unknown;
    assets?: Record<string, {href?: unknown} | undefined>;
}

interface StacCollection {
    features?: StacFeature[];
    links?: StacLink[];
}

function isBbox(b: unknown): b is number[] {
    return Array.isArray(b) && b.length >= 4 && b.slice(0, 4).every(Number.isFinite);
}

/**
 * Give every item an `id`. deck.gl-raster keys its cache of opened sources
 * by `id`, falling back to the array index, which would reuse the wrong
 * source when items are replaced rather than appended.
 */
export function withIds(items: MosaicItemSpec[]): MosaicItemSpec[] {
    return items.map((item) => (item.id ? item : {...item, id: item.url}));
}

/** STAC features -> mosaic items, using `asset`'s href; skipped count too. */
export function stacToItems(
    json: StacCollection,
    baseUrl: string,
    asset: string
): {items: MosaicItemSpec[]; skipped: number} {
    const items: MosaicItemSpec[] = [];
    let skipped = 0;
    for (const f of (json && json.features) || []) {
        const href = f && f.assets && f.assets[asset] && f.assets[asset]!.href;
        // STAC bboxes may be 3D: [w, s, minz, e, n, maxz].
        const raw =
            f && Array.isArray(f.bbox) && f.bbox.length === 6
                ? [f.bbox[0], f.bbox[1], f.bbox[3], f.bbox[4]]
                : f && f.bbox;
        if (typeof href !== 'string' || !isBbox(raw)) {
            skipped += 1;
            continue;
        }
        const url = new URL(href, baseUrl).href;
        items.push({
            id: typeof f.id === 'string' ? f.id : url,
            url,
            bbox: [raw[0], raw[1], raw[2], raw[3]],
        });
    }
    return {items, skipped};
}

/** The absolute URL of a GET `next` link, if any. */
export function nextLink(json: StacCollection, baseUrl: string): string | null {
    const link = ((json && json.links) || []).find(
        (l) => l && l.rel === 'next' && typeof l.href === 'string'
    );
    if (!link || (link.method && link.method.toUpperCase() !== 'GET')) {
        return null;
    }
    return new URL(link.href!, baseUrl).href;
}

async function fetchOk(fetchFn: Fetch, url: string): Promise<Response> {
    const res = await fetchFn(url);
    if (!res.ok) {
        throw new Error(`HTTP ${res.status} for ${url}`);
    }
    return res;
}

/** Fetch a STAC ItemCollection, following GET `next` links up to `max` items. */
export async function loadStacItems(
    url: string,
    asset: string,
    max: number,
    fetchFn: Fetch = (u) => fetch(u)
): Promise<MosaicItemSpec[]> {
    const items: MosaicItemSpec[] = [];
    const seen = new Set<string>();
    let skipped = 0;
    let next: string | null = url;
    while (next && items.length < max && !seen.has(next)) {
        seen.add(next);
        const res = await fetchOk(fetchFn, next);
        const json = (await res.json()) as StacCollection;
        const base = res.url || next;
        const page = stacToItems(json, base, asset);
        items.push(...page.items);
        skipped += page.skipped;
        next = nextLink(json, base);
    }
    if (skipped) {
        console.warn(`DeckMap: skipped ${skipped} STAC item(s) without asset "${asset}" or bbox`);
    }
    return items.slice(0, max);
}

/** Fetch a GDAL VRT and list its source files with deck.gl-raster's parser. */
export async function loadVrtItems(
    url: string,
    parse: (xml: string, vrtUrl: string) => MosaicItemSpec[],
    fetchFn: Fetch = (u) => fetch(u)
): Promise<MosaicItemSpec[]> {
    const res = await fetchOk(fetchFn, url);
    return parse(await res.text(), res.url || url);
}

/** Union of the items' bboxes. */
export function unionBbox(items: MosaicItemSpec[]): Bounds | null {
    if (!items.length) {
        return null;
    }
    let [w, s, e, n] = items[0].bbox;
    for (const {bbox} of items) {
        w = Math.min(w, bbox[0]);
        s = Math.min(s, bbox[1]);
        e = Math.max(e, bbox[2]);
        n = Math.max(n, bbox[3]);
    }
    return [w, s, e, n];
}
