import {describe, expect, it, vi} from 'vitest';
import {
    loadStacItems,
    loadVrtItems,
    nextLink,
    stacToItems,
    unionBbox,
    withIds,
} from '../../src/ts/layers/mosaicItems';

const BASE = 'https://stac.example.com/search?page=1';

function feature(id: string, href: string | null, bbox: number[] = [0, 0, 1, 1]) {
    return {id, bbox, assets: href === null ? {} : {visual: {href}}};
}

function response(body: unknown, url: string, status = 200): Response {
    return {
        ok: status >= 200 && status < 300,
        status,
        url,
        json: async () => body,
        text: async () => String(body),
    } as unknown as Response;
}

describe('stacToItems', () => {
    it('maps features to items, resolving relative hrefs', () => {
        const {items, skipped} = stacToItems(
            {features: [feature('a', '../cog/a.tif'), feature('b', 'https://x.org/b.tif')]},
            'https://h.org/stac/page1.json',
            'visual'
        );
        expect(skipped).toBe(0);
        expect(items).toEqual([
            {id: 'a', url: 'https://h.org/cog/a.tif', bbox: [0, 0, 1, 1]},
            {id: 'b', url: 'https://x.org/b.tif', bbox: [0, 0, 1, 1]},
        ]);
    });

    it('skips features without the asset or a bbox', () => {
        const {items, skipped} = stacToItems(
            {
                features: [
                    feature('a', null),
                    {id: 'b', assets: {visual: {href: 'b.tif'}}},
                    feature('c', 'c.tif'),
                ],
            },
            BASE,
            'visual'
        );
        expect(items.map((i) => i.id)).toEqual(['c']);
        expect(skipped).toBe(2);
    });

    it('reduces 3D bboxes to 2D', () => {
        const {items} = stacToItems(
            {features: [feature('a', 'a.tif', [1, 2, 0, 3, 4, 100])]},
            BASE,
            'visual'
        );
        expect(items[0].bbox).toEqual([1, 2, 3, 4]);
    });
});

describe('nextLink', () => {
    it('follows GET next links only', () => {
        expect(nextLink({links: [{rel: 'next', href: 'p2'}]}, 'https://h.org/s/p1')).toBe(
            'https://h.org/s/p2'
        );
        expect(nextLink({links: [{rel: 'next', href: 'p2', method: 'POST'}]}, BASE)).toBeNull();
        expect(nextLink({links: [{rel: 'self', href: 'p1'}]}, BASE)).toBeNull();
    });
});

describe('loadStacItems', () => {
    const pages: Record<string, unknown> = {
        'https://h.org/p1': {
            features: [feature('a', 'a.tif'), feature('b', 'b.tif')],
            links: [{rel: 'next', href: 'p2'}],
        },
        'https://h.org/p2': {
            features: [feature('c', 'c.tif'), feature('d', null)],
            links: [{rel: 'next', href: 'p1'}], // loop: must stop
        },
    };
    const fetchFn = vi.fn(async (url: string) => response(pages[url], url));

    it('follows pages and stops on a loop', async () => {
        fetchFn.mockClear();
        const warn = vi.spyOn(console, 'warn').mockImplementation(() => undefined);
        const items = await loadStacItems('https://h.org/p1', 'visual', 100, fetchFn);
        expect(items.map((i) => i.id)).toEqual(['a', 'b', 'c']);
        expect(fetchFn).toHaveBeenCalledTimes(2);
        expect(warn).toHaveBeenCalledOnce();
        warn.mockRestore();
    });

    it('stops at max items', async () => {
        fetchFn.mockClear();
        const items = await loadStacItems('https://h.org/p1', 'visual', 2, fetchFn);
        expect(items.map((i) => i.id)).toEqual(['a', 'b']);
        expect(fetchFn).toHaveBeenCalledTimes(1);
    });

    it('rejects on HTTP errors', async () => {
        const failing = async (url: string) => response(null, url, 404);
        await expect(loadStacItems('https://h.org/x', 'visual', 10, failing)).rejects.toThrow(
            'HTTP 404'
        );
    });
});

describe('loadVrtItems', () => {
    it('parses the fetched text against the final URL', async () => {
        const parse = vi.fn(() => [
            {id: 'u', url: 'u', bbox: [0, 0, 1, 1] as [number, number, number, number]},
        ]);
        const fetchFn = async () => response('<VRTDataset/>', 'https://h.org/m.vrt');
        await loadVrtItems('https://h.org/m.vrt', parse, fetchFn);
        expect(parse).toHaveBeenCalledWith('<VRTDataset/>', 'https://h.org/m.vrt');
    });
});

describe('withIds / unionBbox', () => {
    it('defaults ids to urls and keeps given ids', () => {
        expect(
            withIds([
                {url: 'a', bbox: [0, 0, 1, 1]},
                {url: 'b', id: 'B', bbox: [0, 0, 1, 1]},
            ]).map((i) => i.id)
        ).toEqual(['a', 'B']);
    });

    it('unions bboxes', () => {
        expect(
            unionBbox([
                {url: 'a', bbox: [0, 1, 2, 3]},
                {url: 'b', bbox: [-1, 2, 1, 5]},
            ])
        ).toEqual([-1, 1, 2, 5]);
        expect(unionBbox([])).toBeNull();
    });
});
