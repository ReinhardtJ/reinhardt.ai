import { matchesSupply } from "./acquisition";
import type { Edition, Research, ResourceLink } from "../api/types";
import type { AlbumView } from "./catalog";
import { fold, plural } from "./format";

export interface AlbumFilters {
  type: string;
  source: string;
  supply?: string;
  provider?: string;
  query: string;
}

export const ALBUM_SOURCES: [string, string][] = [
  ["no-stream", "Ohne TIDAL-Albumlink"],
  ["stream", "Mit TIDAL-Albumlink"],
];

const hasStream = (links: ResourceLink[]) => links.some((l) => l.provider === "TIDAL" && l.url);

export function filterAlbums(albums: readonly AlbumView[], { type, source, supply, provider, query }: AlbumFilters) {
  const q = fold(query.trim());
  return albums.filter((a) => {
    if (type && !a.types.includes(type)) return false;
    if (source === "stream" && !hasStream(a.links)) return false;
    if (source === "no-stream" && hasStream(a.links)) return false;
    if (!matchesSupply(a.acquisition, supply, provider)) return false;
    const text = [a.title, a.artist, ...a.editions.map((e) => e.title), ...a.members.flatMap((t) => [t.artist, t.display_title])];
    return fold(text.join(" ")).includes(q);
  });
}

export function albumTotal(albums: readonly AlbumView[]) {
  const editions = albums.reduce((n, a) => n + a.editions.length, 0);
  return plural(albums.length, "Album", "Alben") + " · " + plural(editions, "Ausgabe", "Ausgaben");
}

/** Release type, year and number of indexed tracks, for an album tile. */
export function albumTileMeta(a: AlbumView) {
  const kind = a.types.includes("Compilation") ? "Compilation" : a.types[0];
  return [kind, a.year, a.members.length + " im Index"].filter(Boolean).join(" · ");
}

export const albumSubtitle = (a: AlbumView) => [a.kind, a.year].filter(Boolean).join(" · ");

export const editionCaption = (e: Edition) =>
  [e.country, e.release_date, e.format, e.total_tracks && e.total_tracks + " Titel"].filter(Boolean).join(" · ");

export function researchSummary(research: Iterable<Research>) {
  const items = [...research];
  const matched = items.filter((r) => r.outcome === "matched").length;
  return matched + " von " + items.length + " recherchierten Titeln zugeordnet →";
}

export interface TrackEdition {
  album: AlbumView;
  edition: Edition;
}

/** The editions of the given albums on which a track appears. */
export const editionsWithTrack = (albums: readonly AlbumView[], trackId: number): TrackEdition[] =>
  albums.flatMap((album) =>
    album.editions
      .filter((e) => e.tracks.some((r) => r.track_id === trackId))
      .map((edition) => ({ album, edition })),
  );
