import type { OfferCheck, ResourceLink } from "../api/types";
import type { AlbumView, Catalog } from "./catalog";
import { safeHref } from "./links";

export interface Acquisition {
  links: ResourceLink[];
  checked: boolean;
}

export const sharedFilters = {
  available: "Beschaffbar",
  missing: "Ohne bestätigtes Angebot",
  free: "Kostenlos",
  lossless: "Verlustfrei",
  de: "Für DE bestätigt",
  checked: "Geprüft",
  open: "Geprüft, noch offen",
  unchecked: "Ungeprüft",
};

export const trackFilters = {
  ...sharedFilters,
  single: "Einzeln erhältlich",
  album: "Nur über Album belegt",
};

export function acquisition(links: ResourceLink[], checks: OfferCheck[] = []): Acquisition {
  const sources = links.filter(l => l.kind !== "stream");
  return {
    checked: checks.length > 0 || sources.some(l => l.status !== "unchecked"),
    links: sources.filter(l => l.status === "available" && l.offer?.confidence !== "probable" && safeHref(l.url)),
  };
}

export function forTrack(id: number, direct: ResourceLink[], albums: AlbumView[], checks?: OfferCheck[]) {
  const inherited = albums.flatMap(a => a.editions.flatMap(e =>
    e.tracks.some(t => t.track_id === id) ? e.links.filter(l => l.offer?.track_ids.includes(id)) : [],
  ));
  return acquisition([...direct, ...inherited], checks);
}

export const lossless = (link: ResourceLink) => link.offer?.formats.some(f => f.lossless === 1) ?? false;

export function matchesSupply({ links, checked }: Acquisition, filter?: string, provider?: string) {
  const options = provider ? links.filter(l => l.provider === provider) : links;
  if (provider && !options.length) return false;
  switch (filter) {
    case "available": return options.length > 0;
    case "missing": return !links.length;
    case "checked": return checked;
    case "open": return checked && !links.length;
    case "unchecked": return !checked;
    case "free": return options.some(l => l.kind === "free");
    case "lossless": return options.some(lossless);
    case "de": return options.some(l => l.country === "DE");
    case "single": return options.some(l => l.track_id != null);
    case "album": return options.length > 0 && links.every(l => l.release_id != null);
    default: return true;
  }
}

export function providers(items: Iterable<Acquisition>): [string, string][] {
  const names = new Set<string>();
  for (const { links } of items) for (const l of links) names.add(l.provider);
  return [...names].sort().map(p => [p, p]);
}

export function summarize(catalog: Catalog) {
  const songs = catalog.tracks.filter(t => catalog.kinds.get(t.id) === "song");
  const targets = songs.filter(t => t.original !== "yes" && catalog.acquisition.get(t.id)!.links.length);
  const count = (filter: string) =>
    songs.filter(t => matchesSupply(catalog.acquisition.get(t.id)!, filter)).length;
  return {
    total: songs.length, available: count("available"), checked: count("checked"),
    free: count("free"), lossless: count("lossless"), de: count("de"),
    albums: catalog.albums.filter(a => a.acquisition.links.length).length,
    targets: targets.map(t => ({ id: t.id, links: catalog.acquisition.get(t.id)!.links })),
  };
}
