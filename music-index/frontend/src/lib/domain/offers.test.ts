import { describe, expect, it } from "vitest";
import type { Edition, OfferDetails, ResourceLink } from "../api/types";
import { offerRows, priceLabel, qualityLabel } from "./offers";

const offer: OfferDetails = {
  delivery: "digital", price_minor: 799, currency: "USD", price_type: "minimum",
  confidence: "confirmed", track_ids: [1], notes: null,
  formats: [{ format: "FLAC", lossless: 1, bit_depth: 16, sample_rate_hz: 44100 }],
};
const link: ResourceLink = {
  id: 8, provider: "Store", status: "available", track_id: null, country: null,
  checked_at: "2026-01-01", url: "https://example.org/product", kind: "purchase",
  source: "Shop", release_id: 3, offer,
};
describe("offers", () => {
  it("only attributes a release to its verified recordings", () => {
    const edition = { id: 3, links: [link], tracks: [{ track_id: 1 }, { track_id: 2 }] } as Edition;
    expect(offerRows([], [edition], 1)).toHaveLength(1);
    expect(offerRows([], [edition], 2)).toHaveLength(0);
    expect(offerRows([], [edition], 3)).toHaveLength(0);
  });
  it("excludes streaming, unavailable and unsafe links and sorts free offers first", () => {
    const rows = offerRows([link, { ...link, kind: "stream" }, { ...link, kind: "free" },
      { ...link, status: "unavailable" }, { ...link, url: "javascript:void(0)" }], []);
    expect(rows.map(r => r.link.kind)).toEqual(["free", "purchase"]);
  });
  it("distinguishes minimum price, free and open pricing", () => {
    expect(priceLabel(link)).toMatch(/ab 7,99\sUSD/);
    expect(priceLabel({ ...link, kind: "free" })).toBe("Kostenlos");
    expect(priceLabel({ ...link, kind: "name_your_price", offer: undefined })).toBe("Freie Preiswahl");
    expect(qualityLabel(link)).toBe("FLAC · 16 Bit · 44,1 kHz");
  });
});
