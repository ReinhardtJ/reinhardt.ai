import { matchesSupply, providers, trackFilters } from "./acquisition";
import type { Track } from "../api/types";
import type { Catalog } from "./catalog";
import { compareText, fold, kbps } from "./format";
import { qualityKey } from "./quality";
import type { Params } from "./routing";
import {
  GAPS,
  gap,
  IDENTIFIER_FILTERS,
  type IdentifierFilter,
  KIND_NAMES,
  ORIGIN_LABELS,
  RESEARCH_FILTERS,
} from "./vocabulary";

/** A library row. In a playlist view the same track can appear at several positions. */
export type ListedTrack = Track & { playlistPosition?: number };

export interface FilterControl {
  key: string;
  /** Label of the empty choice, also the accessible name. */
  title: string;
  options: [value: string, label: string][];
  value: string;
}

const entries = (values: Record<string, string>) => Object.entries(values);

/**
 * The filter selects for the current catalog. Unknown values of known filters are dropped
 * from the returned filters; other parameters, such as the search query, pass through.
 */
export function filterControls(catalog: Catalog, params: Params) {
  const formats = Object.fromEntries(
    [...new Set(catalog.local.map((t) => t.format ?? "null"))].sort().map((k) => [k, k]),
  );
  // Plain objects sort integer keys, so playlists appear by id.
  const playlists = Object.fromEntries(
    catalog.tracks.flatMap((t) => t.playlists.map((p) => [p.id, p.platform + " · " + p.name])),
  );
  const buckets = Object.fromEntries(catalog.quality.map((b) => [b.key, b.label]));
  const rated = catalog.tracks.some((t) => t.rating);
  type Definition = [key: string, title: string, values: Record<string, string>];
  const optional = (present: boolean, definition: Definition) => (present ? [definition] : []);
  const definitions: Definition[] = [
    ...optional(catalog.research.size > 0, ["research", "Recherche", RESEARCH_FILTERS]),
    ["supply", "Beschaffbarkeit", trackFilters],
    ["provider", "Alle Anbieter", Object.fromEntries(providers(catalog.acquisition.values()))],
    ["ids", "Alle Kennungen", IDENTIFIER_FILTERS],
    ...optional(catalog.hints.size > 0, ["hints", "Albumangaben", { many: "Mehrere Albumangaben" }]),
    ...optional(catalog.kinds.size > 0, ["kind", "Alle Inhalte", KIND_NAMES]),
    ...optional(Object.keys(playlists).length > 0, ["playlist", "Alle Playlists", playlists]),
    [
      "tag",
      "Alle Tags",
      Object.fromEntries(GAPS.map((g) => [g.key, g.name + (g.key === "core" ? " fehlen" : " fehlt")])),
    ],
    ["original", "Originalstatus", ORIGIN_LABELS],
    ["listening", "Hörverhalten", {
      played: "Gehört",
      unplayed: "Nicht gehört",
      ...(catalog.tracks.some((t) => t.favorite) ? { favorite: "Favoriten" } : {}),
      ...(rated ? { rated: "Bewertet" } : {}),
    }],
    ["file", "Alle Dateien", { local: "Lokal", missing: "Fehlt lokal", videos: "Videos", ...formats }],
    ["quality", "Audioqualität", buckets],
  ];
  const filters: Params = { ...params };
  const controls: FilterControl[] = [];
  const add = (key: string, title: string, values: Record<string, string>) => {
    const valid = Object.hasOwn(values, filters[key] ?? "");
    if (!valid) delete filters[key];
    controls.push({ key, title, options: entries(values), value: valid ? filters[key]! : "" });
  };
  for (const [key, title, values] of definitions) add(key, title, values);
  add("sort", filters.playlist ? "Playlist-Reihenfolge" : "Interpret A–Z", {
    ...(filters.playlist ? { artist: "Interpret A–Z" } : {}),
    title: "Titel A–Z",
    duration: "Dauer absteigend",
    bitrate: "Bitrate absteigend",
    size: "Größe absteigend",
    plays: "Am meisten gehört",
    played: "Zuletzt gehört",
    ...(rated ? { rating: "Bewertung absteigend" } : {}),
  });
  return { controls, filters, active: controls.some((c) => c.value) };
}

function searchText(t: Track, catalog: Catalog) {
  const r = catalog.research.get(t.id);
  return [
    t.artist,
    t.title,
    t.album,
    t.album_artist,
    t.path,
    t.recording_mbid,
    r?.recording_mbid,
    r?.canonical_title,
    r?.artist_credit,
    ...(catalog.isrcs.get(t.id) ?? []),
  ].join(" ");
}

function listeningMatches(t: Track, filter: string | undefined) {
  switch (filter) {
    case "played": return t.play_count > 0;
    case "unplayed": return !t.play_count;
    case "favorite": return t.favorite;
    case "rated": return !!t.rating;
    default: return true;
  }
}

function fileMatches(t: Track, file: string | undefined) {
  if (!file) return true;
  if (file === "missing") return !t.present;
  return t.present && (file === "local" || file === t.format || (file === "videos" && !!t.is_video));
}

/** MusicBrainz recording of a track: the research result, else the file tag. */
export const recordingMbid = (t: Track, catalog: Catalog) =>
  catalog.research.get(t.id)?.recording_mbid ?? t.recording_mbid;

/** The track's own TIDAL check, an available link first. Album links do not count. */
export const tidalLink = (t: Track, catalog: Catalog) => {
  const links = catalog.research.get(t.id)?.links.filter((l) => l.provider === "TIDAL") ?? [];
  return links.find((l) => l.status === "available") ?? links[0];
};

export const onTidal = (t: Track, catalog: Catalog) => tidalLink(t, catalog)?.status === "available";

function identifiersMatch(t: Track, catalog: Catalog, filter: string | undefined) {
  if (!filter) return true;
  const [negated, key] = filter.startsWith("no-") ? [true, filter.slice(3)] : [false, filter];
  const present = {
    tidal: () => onTidal(t, catalog),
    mbid: () => !!recordingMbid(t, catalog),
    isrc: () => !!catalog.isrcs.get(t.id)?.length,
  }[key as Exclude<IdentifierFilter, `no-${string}`>]();
  return present !== negated;
}

const SORT_COLUMNS = { duration: "duration_seconds", bitrate: "bitrate_bps", size: "size_bytes",
  plays: "play_count", rating: "rating" } as const;

/** Library rows, with filters already validated by `filterControls`. */
export function listTracks(catalog: Catalog, filters: Params): ListedTrack[] {
  const q = fold((filters.q ?? "").trim());
  const source: ListedTrack[] = filters.playlist
    ? catalog.tracks.flatMap((t) =>
        t.playlists
          .filter((p) => String(p.id) === filters.playlist)
          .map((p) => ({ ...t, playlistPosition: p.position })),
      )
    : catalog.tracks;
  const missing = filters.tag ? gap(filters.tag) : undefined;
  const rows = source.filter((t) => {
    const research = catalog.research.get(t.id);
    if (!matchesSupply(catalog.acquisition.get(t.id)!, filters.supply, filters.provider)) return false;
    if (filters.hints && !catalog.hints.has(t.id)) return false;
    if (filters.kind && catalog.kinds.get(t.id) !== filters.kind) return false;
    if (filters.research && (!research || (filters.research !== "all" && research.outcome !== filters.research)))
      return false;
    if (missing && (!t.present || !missing.isMissing(t))) return false;
    if (filters.original && (!t.present || t.original !== filters.original)) return false;
    if (filters.quality && (!t.present || qualityKey(t) !== filters.quality)) return false;
    if (!fileMatches(t, filters.file)) return false;
    if (!listeningMatches(t, filters.listening)) return false;
    if (!identifiersMatch(t, catalog, filters.ids)) return false;
    return !q || fold(searchText(t, catalog)).includes(q);
  });
  const column = SORT_COLUMNS[filters.sort as keyof typeof SORT_COLUMNS];
  return rows.sort((a, b) => {
    if (filters.playlist && !filters.sort) return a.playlistPosition! - b.playlistPosition!;
    if (filters.sort === "played") return compareText(b.last_played_at ?? "", a.last_played_at ?? "");
    if (column) return (b[column] || 0) - (a[column] || 0);
    const order =
      filters.sort === "title"
        ? 0
        : Number(!a.artist) - Number(!b.artist) || compareText(a.artist || "", b.artist || "");
    return order || compareText(a.display_title, b.display_title);
  });
}

export const audioLabel = (t: Track) =>
  t.sha256 ? [t.format, kbps(t.bitrate_bps) ? kbps(t.bitrate_bps) + " kb/s" : ""].join(" · ") : "–";
