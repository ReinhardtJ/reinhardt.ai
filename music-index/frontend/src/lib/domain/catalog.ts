import { acquisition, forTrack, type Acquisition } from "./acquisition";
import type {
  Album,
  ContentKind,
  LibraryResponse,
  OfferCheck,
  ProcurementItem,
  Research,
  ResourceLink,
  Track,
} from "../api/types";
import { qualityBuckets, type QualityBucket } from "./quality";
import { shuffle } from "./shuffle";

/** An album group with the derived fields the browser needs. */
export interface AlbumView extends Album {
  acquisition: Acquisition;
  /** Distinct library tracks on any edition. */
  members: Track[];
  year: string | undefined;
  /** Release types, from a kind such as "Album / Compilation". */
  types: string[];
  links: ResourceLink[];
}

/** The library response, indexed once per load. */
export interface Catalog {
  acquisition: Map<number, Acquisition>;
  unassignedLinks: Map<number, ResourceLink[]>;
  offerChecks: Record<string, OfferCheck[]>;
  tracks: Track[];
  local: Track[];
  byId: Map<number, Track>;
  research: Map<number, Research>;
  kinds: Map<number, ContentKind | null>;
  hints: Map<number, string[]>;
  isrcs: Map<number, string[]>;
  albums: AlbumView[];
  albumById: Map<number, AlbumView>;
  albumsByTrack: Map<number, AlbumView[]>;
  albumTypes: string[];
  /** One cover per album among local tracks, in a stable shuffled order. */
  covers: Track[];
  quality: QualityBucket[];
  /** The shopping list as loaded; later edits live in the procurement state. */
  procurement: ProcurementItem[];
  modified: number;
}

const byTrackId = <T>(record: Record<string, T> | undefined) =>
  new Map(Object.entries(record ?? {}).map(([id, value]) => [Number(id), value]));

function albumView(album: Album, byId: Map<number, Track>, checks: Catalog["offerChecks"]): AlbumView {
  const links = album.editions.flatMap(e => e.links);
  const ids = new Set(album.editions.flatMap((e) => e.tracks.map((r) => r.track_id)));
  return {
    ...album,
    members: [...ids].flatMap((id) => byId.get(id) ?? []),
    year:
      album.first_release_date?.slice(0, 4) ||
      album.editions
        .map((e) => e.release_date?.slice(0, 4))
        .filter(Boolean)
        .sort()[0],
    types: (album.kind || "Sonstige").split(" / "),
    links,
    acquisition: acquisition(links, album.editions.flatMap(e => checks["r" + e.id] ?? [])),
  };
}

function uniqueCovers(local: readonly Track[]) {
  const unique = new Map<string, Track>();
  for (const t of local) {
    const key = t.album || t.sha256 || "";
    if (t.has_cover && !unique.has(key)) unique.set(key, t);
  }
  return shuffle([...unique.values()], 72);
}

export function buildCatalog(data: LibraryResponse): Catalog {
  const tracks = data.tracks;
  const local = tracks.filter((t) => t.present);
  const byId = new Map(tracks.map((t) => [t.id, t]));
  const checks = data.offer_checks ?? {};
  const albums = (data.albums ?? []).map((a) => albumView(a, byId, checks));
  const albumsByTrack = new Map<number, AlbumView[]>();
  for (const album of albums) {
    for (const id of new Set(album.editions.flatMap((e) => e.tracks.map((r) => r.track_id)))) {
      albumsByTrack.set(id, [...(albumsByTrack.get(id) ?? []), album]);
    }
  }
  return {
    tracks,
    local,
    byId,
    research: byTrackId(data.research),
    unassignedLinks: byTrackId(data.unassigned_links),
    offerChecks: checks,
    acquisition: new Map(tracks.map(({ id }) => [id, forTrack(
      id, data.research[id]?.links ?? data.unassigned_links?.[id] ?? [],
      albumsByTrack.get(id) ?? [], checks["t" + id],
    )])),
    kinds: byTrackId(data.kinds),
    hints: byTrackId(data.hints),
    isrcs: byTrackId(data.isrcs),
    albums,
    albumById: new Map(albums.map((a) => [a.id, a])),
    albumsByTrack,
    albumTypes: [...new Set(albums.flatMap((a) => a.types))].sort(),
    covers: uniqueCovers(local),
    quality: qualityBuckets(local),
    procurement: data.procurement ?? [],
    modified: data.modified,
  };
}

/** Initial shelf: covers beyond those on the wall, or any local tracks. */
export const initialShelf = (c: Catalog) => (c.covers.length >= 39 ? c.covers.slice(32) : c.local);

/** A reshuffled shelf, preferring tracks with covers. */
export const shuffledShelf = (c: Catalog, seed?: number) =>
  shuffle(c.covers.length >= 7 ? c.covers : c.local, seed);

export const sum = (tracks: readonly Track[], key: "duration_seconds" | "size_bytes") =>
  tracks.reduce((n, t) => n + (t[key] || 0), 0);
