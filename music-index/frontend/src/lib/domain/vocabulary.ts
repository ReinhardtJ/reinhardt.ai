import type { ContentKind, LinkKind, Origin, ResearchOutcome, ResourceLink, TagKey, Track } from "../api/types";

export const TAG_NAMES: Record<TagKey, string> = {
  title: "Titel",
  artist: "Interpret",
  album: "Album",
  album_artist: "Albuminterpret",
  track_number: "Titelnummer",
  disc_number: "Discnummer",
  date: "Datum",
  genre: "Genre",
};
export const CORE_TAGS: TagKey[] = ["title", "artist", "album"];

export const tagName = (key: string) => TAG_NAMES[key as TagKey];

export const ORIGIN_LABELS: Record<Origin, string> = {
  yes: "Bestätigt",
  no: "Kein Original",
  unknown: "Ungeklärt",
};
export const originLabel = (origin: string | null) => ORIGIN_LABELS[origin as Origin] ?? "–";

export const KIND_NAMES: Record<ContentKind, string> = { song: "Einzeltitel", mix: "Mix" };

export const RESEARCH_FILTERS = {
  all: "Alle recherchierten Titel",
  matched: "Zugeordnet",
  review: "Zu prüfen",
  unknown: "Offen",
};
export const IDENTIFIER_FILTERS = {
  tidal: "Bei TIDAL",
  "no-tidal": "Nicht bei TIDAL",
  mbid: "Mit MusicBrainz-ID",
  "no-mbid": "Ohne MusicBrainz-ID",
  isrc: "Mit ISRC",
  "no-isrc": "Ohne ISRC",
};
export type IdentifierFilter = keyof typeof IDENTIFIER_FILTERS;
export const RESEARCH_STATES: Record<ResearchOutcome, string> = {
  matched: "Zugeordnet",
  review: "Zu prüfen",
  unknown: "Offen",
  error: "Fehler",
  rejected: "Verworfen",
};

export const LINK_KINDS: Record<LinkKind, string> = {
  stream: "Streaming",
  purchase: "Kaufen",
  free: "Gratis-Download",
  name_your_price: "Preis selbst wählen",
};

export const LINK_STATES: Record<ResourceLink["status"], string> = {
  available: "Verfügbar",
  unavailable: "Nicht verfügbar",
  uncertain: "Unklar",
  error: "Prüfungsfehler",
  unchecked: "Ungeprüft",
};

/** Kinds of missing data that the coverage bars and the tag filter know about. */
export type GapKey = "core" | TagKey | "cover" | "mbid";

export interface Gap {
  key: GapKey;
  name: string;
  isMissing: (t: Track) => boolean;
}

export const GAPS: Gap[] = [
  { key: "core", name: "Basis-Tags", isMissing: (t) => CORE_TAGS.some((k) => t.missing_tags.includes(k)) },
  ...(Object.entries(TAG_NAMES) as [TagKey, string][]).map(([key, name]) => ({
    key,
    name,
    isMissing: (t: Track) => t.missing_tags.includes(key),
  })),
  { key: "cover", name: "Cover", isMissing: (t) => !t.has_cover },
  { key: "mbid", name: "MusicBrainz-ID", isMissing: (t) => !t.recording_mbid },
];
export const gap = (key: string) => GAPS.find((g) => g.key === key);

/** The tag gaps shown on the overview panel, in order. */
export const OVERVIEW_GAPS: GapKey[] = ["core", "album_artist", "cover", "mbid", "genre"];
