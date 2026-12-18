import type { ProcurementItem, ProcurementTarget, ResourceLink, Track } from "../api/types";
import type { AlbumView, Catalog } from "./catalog";
import { priceLabel } from "./offers";

/** A shopping-list entry resolved against the catalog. */
export type ProcurementEntry = ProcurementItem &
  ({ kind: "track"; track: Track } | { kind: "album"; album: AlbumView });

export const targetOf = (entry: ProcurementItem): ProcurementTarget =>
  entry.track_id != null ? { track_id: entry.track_id } : { album_id: entry.album_id! };

export const sameTarget = (entry: ProcurementItem, target: ProcurementTarget) =>
  "track_id" in target ? entry.track_id === target.track_id : entry.album_id === target.album_id;

/** Entries whose track or album is in the loaded catalog, in priority order. */
export function resolveEntries(items: readonly ProcurementItem[], catalog: Catalog): ProcurementEntry[] {
  return items.flatMap((item): ProcurementEntry[] => {
    const track = item.track_id != null ? catalog.byId.get(item.track_id) : undefined;
    if (track) return [{ ...item, kind: "track", track }];
    const album = item.album_id != null ? catalog.albumById.get(item.album_id) : undefined;
    return album ? [{ ...item, kind: "album", album }] : [];
  });
}

/** Free first, then the lowest euro price, then other currencies, then offers without a price. */
function cost(link: ResourceLink) {
  if (link.kind === "free") return 0;
  const d = link.offer;
  if (d?.price_minor == null || !d.currency) return 3e9;
  return d.currency === "EUR" ? d.price_minor : 2e9 + d.price_minor;
}

/** The cheapest confirmed offer as "price · shop", with the number of further offers. */
export function bestOffer(links: readonly ResourceLink[]) {
  const best = [...links].sort((a, b) => cost(a) - cost(b))[0];
  if (!best) return null;
  return { label: priceLabel(best) + " · " + best.provider, more: links.length - 1 };
}

/** Move one id to a new index, for drag and drop and the arrow buttons. */
export function moved(ids: readonly number[], id: number, index: number) {
  const rest = ids.filter((other) => other !== id);
  const at = Math.max(0, Math.min(index, rest.length));
  return [...rest.slice(0, at), id, ...rest.slice(at)];
}
