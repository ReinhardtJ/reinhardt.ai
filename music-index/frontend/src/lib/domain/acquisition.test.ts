import { describe, expect, it } from "vitest";
import type { Album, OfferDetails, ResourceLink, Track } from "../api/types";
import { acquisition, matchesSupply, summarize } from "./acquisition";
import { filterAlbums } from "./albums";
import { estimate } from "./budget";
import { buildCatalog } from "./catalog";
import { filterControls, listTracks } from "./library";

function price(id: number, amount: number, options: Partial<OfferDetails> = {}): ResourceLink {
  return {
    id, track_id: id, release_id: null, provider: "Store", status: "available",
    kind: "purchase", url: "https://example.org/" + id,
    source: "Shop", country: "DE", checked_at: "2026-01-01",
    offer: {
      price_minor: amount, currency: "EUR", price_type: "fixed", delivery: "digital",
      confidence: "confirmed", notes: null, formats: [], track_ids: [], ...options,
    },
  };
}

const albumOffer = { ...price(9, 250, { track_ids: [1, 2, 4] }), track_id: null, release_id: 8 };
const tidal = { ...price(10, 0), kind: "stream", provider: "TIDAL" } as ResourceLink;
const uncertain = { ...price(11, 100), status: "uncertain" } as ResourceLink;
const album = {
  id: 7, artist: "Artist", title: "Album",
  editions: [
    { id: 8, title: "Standard", links: [albumOffer], tracks: [{ track_id: 1 }, { track_id: 2 }, { track_id: 3 }] },
    { id: 10, title: "Bonus", links: [tidal], tracks: [{ track_id: 4 }] },
  ],
} as Album;

function fixture() {
  return buildCatalog({
    modified: 0, research: {}, kinds: { 1: "song", 2: "song", 3: "song", 4: "song", 5: "mix" },
    tracks: [1, 2, 3, 4, 5].map(id => ({
      id, display_title: String(id), artist: "Artist", original: id === 2 ? "yes" : null,
      present: id === 2, playlists: [], missing_tags: [],
    }) as unknown as Track),
    unassigned_links: { 1: [price(1, 110)], 3: [uncertain], 4: [tidal], 5: [price(5, 120)] },
    albums: [album],
  });
}

describe("acquisition", () => {
  it("counts songs once and excludes owned originals only from the shopping estimate", () => {
    const { targets, ...stats } = summarize(fixture());
    expect(stats).toEqual({ total: 4, checked: 3, available: 2, de: 2, free: 0, lossless: 0, albums: 1 });
    expect(targets.map(t => t.id)).toEqual([1]);
  });
  it("requires the correct edition and explicit coverage, independent of streaming", () => {
    const catalog = fixture();
    const ids = (supply: string) => {
      const { filters } = filterControls(catalog, { supply, kind: "song" });
      return listTracks(catalog, "bibliothek", filters).map(t => t.id);
    };
    expect(ids("available")).toEqual([1, 2]);
    expect(ids("album")).toEqual([2]);
    expect(ids("single")).toEqual([1]);
    expect(ids("missing")).toEqual([3, 4]);
    expect(ids("open")).toEqual([3]);
    expect(ids("unchecked")).toEqual([4]);
    expect(filterAlbums(catalog.albums, { query: "", type: "", supply: "available", source: "stream" })).toHaveLength(1);
    expect(filterAlbums(catalog.albums, { query: "", type: "", supply: "free", source: "" })).toHaveLength(0);
  });
  it("checks provider and format on the same offer", () => {
    const item = acquisition([price(1, 100), { ...price(2, 0), kind: "free", provider: "Label" }]);
    expect(matchesSupply(item, "free", "Store")).toBe(false);
    expect(matchesSupply(item, "free", "Label")).toBe(true);
    expect(acquisition([tidal, uncertain, { ...price(1, 10), url: null }]).links).toEqual([]);
  });
});

describe("cost estimate", () => {
  it("counts an album only once and uses free offers when available", () => {
    const targets = [1, 2].map(id => ({ id, links: [price(id, 150), albumOffer] }));
    expect(estimate(targets, null, false)).toMatchObject({ covered: 2, total: 2.5, albums: 1 });
    targets[0]!.links.push({ ...price(3, 0), kind: "free" });
    expect(estimate(targets, null, false)).toMatchObject({ covered: 2, total: 1.5, albums: 0 });
  });
  it("uses an unavoidable album before paying separately for other tracks on it", () => {
    const targets = [{ id: 1, links: [price(1, 50), albumOffer] }, { id: 2, links: [albumOffer] }];
    expect(estimate(targets, null, true)).toMatchObject({ total: 2.5, singles: 0, albums: 1 });
  });
  it("converts minimum prices and prefers lossless when requested", () => {
    const fx = { date: "2026-01-01", rates: { USD: 1.25 } };
    const hq = price(2, 250, { currency: "USD", price_type: "minimum",
      formats: [{ format: "FLAC", lossless: 1, bit_depth: 16, sample_rate_hz: 44100 }] });
    const targets = [{ id: 1, links: [price(1, 99), hq] }];
    expect(estimate(targets, fx, true)).toMatchObject({ total: 2, minimum: true });
    expect(estimate(targets, fx, false).total).toBe(0.99);
    expect(estimate(targets, null, true).total).toBe(0.99);
  });
  it("does not presume that a variable price or missing currency rate means free", () => {
    const targets = [
      { id: 1, links: [price(1, 150, { currency: "GBP" })] },
      { id: 2, links: [price(2, 0, { price_minor: null, price_type: "variable" })] },
    ];
    expect(estimate(targets, null, false)).toMatchObject({ covered: 0, unknown: 1, missingRate: 1 });
  });
});
