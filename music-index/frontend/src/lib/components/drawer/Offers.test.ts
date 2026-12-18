import { render } from "@testing-library/svelte";
import { expect, it } from "vitest";
import type { ResourceLink } from "../../api/types";
import { appContext, MusicIndexApp } from "../../state/app.svelte";
import { createApiClient } from "../../api/client";
import { buildCatalog } from "../../domain/catalog";
import Offers from "./Offers.svelte";

it("renders an actual purchase link and separates failed checks from missing offers", () => {
  const app = new MusicIndexApp(createApiClient());
  app.library.catalog = buildCatalog({
    tracks: [], albums: [], research: {}, kinds: {}, modified: 0,
    offer_checks: { t1: [{
      checked_at: "2026-01-03", country: "DE", provider: "Other", outcome: "error", reason: "HTTP 503",
    }] },
  });
  const link: ResourceLink = {
    id: 8, provider: "Store", status: "available", track_id: 1, country: "DE",
    checked_at: "2026-01-01", url: "https://example.org/product", kind: "purchase",
    source: "Shop", release_id: null,
    offer: {
      delivery: "digital", price_minor: 129, currency: "EUR", price_type: "fixed",
      confidence: "confirmed", track_ids: [], notes: null,
      formats: [{ format: "FLAC", lossless: 1, bit_depth: 16, sample_rate_hz: 44100 }],
    },
  };
  const page = render(Offers, {
    props: { editions: [], direct: [link], trackId: 1 }, context: appContext(app),
  });
  expect(page.getByRole("link").getAttribute("href")).toBe(link.url);
  expect(page.getByRole("link").textContent).toMatch(/1,29\sEUR/);
  expect(page.getByRole("link").textContent).toContain("FLAC");
  expect(page.getByText(/Abruf fehlgeschlagen/)).toBeTruthy();
});
