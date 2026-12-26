/** Shapes of the JSON API served by `music_index.web`. */

export type Origin = "yes" | "no" | "unknown";

export type TagKey =
  | "title"
  | "artist"
  | "album"
  | "album_artist"
  | "track_number"
  | "disc_number"
  | "date"
  | "genre";

export interface PlaylistMembership {
  track_id: number;
  id: number;
  name: string;
  platform: string;
  playlist_url: string;
  position: number;
  /** When the platform says it was added (UTC), null if unknown. */
  added_at: string | null;
  external_id: string | null;
  url: string | null;
  duration_seconds: number | null;
}

/** One row of the `library` view: a track with its representative file, if any. */
export interface Track {
  id: number;
  notes: string | null;
  title: string | null;
  artist: string | null;
  album: string | null;
  present: boolean;
  path: string | null;
  sha256: string | null;
  original: Origin | null;
  multiple_versions?: boolean;
  source: string | null;
  purchased_on: string | null;
  album_artist: string | null;
  track_number: string | null;
  disc_number: string | null;
  date: string | null;
  genre: string | null;
  recording_mbid: string | null;
  codec: string | null;
  duration_seconds: number | null;
  size_bytes: number | null;
  bitrate_bps: number | null;
  sample_rate_hz: number | null;
  channels: number | null;
  bit_depth: number | null;
  lossless: boolean | null;
  is_video: boolean | null;
  has_cover: boolean | null;
  missing_tags: string[];
  error: string | null;
  playlists: PlaylistMembership[];
  play_count: number;
  last_played_at: string | null;
  favorite: boolean;
  favorited_at: string | null;
  /** 1 to 5, null if not rated. */
  rating: number | null;
  placeholders: TagKey[];
  display_title: string;
  format: string | null;
}

export type LinkKind = "purchase" | "free" | "stream" | "name_your_price";

export interface ResourceLink {
  offer?: OfferDetails;
  id: number;
  track_id: number | null;
  release_id: number | null;
  provider: string;
  kind: LinkKind;
  url: string | null;
  status: "available" | "unavailable" | "uncertain" | "error" | "unchecked";
  country: string | null;
  source: string;
  checked_at: string;
}

export interface ReleaseTrack {
  release_id: number;
  track_id: number;
  disc: number;
  position: number;
  number: string | null;
  source: string;
  confidence: string;
  verified: number;
}

export interface Edition {
  id: number;
  album_id: number;
  release_mbid: string | null;
  title: string;
  release_date: string | null;
  country: string | null;
  label: string | null;
  barcode: string | null;
  catalog_number: string | null;
  format: string | null;
  total_tracks: number | null;
  tracks: ReleaseTrack[];
  links: ResourceLink[];
}

export interface Album {
  id: number;
  group_mbid: string | null;
  title: string;
  artist: string;
  kind: string | null;
  first_release_date: string | null;
  cover_url: string | null;
  notes: string | null;
  editions: Edition[];
}

export type ResearchOutcome = "matched" | "review" | "unknown" | "error" | "rejected";

export interface Candidate {
  mbid: string;
  artist: string;
  title: string;
  seconds: number | null;
}

export interface Research {
  id: number;
  track_id: number;
  batch: string;
  cohort: string;
  source: string;
  outcome: ResearchOutcome;
  recording_mbid: string | null;
  candidates: Candidate[];
  reason: string;
  checked_at: string;
  manual: number;
  import_key: string;
  canonical_title: string | null;
  artist_credit: string | null;
  version: string | null;
  links: ResourceLink[];
}

export type ContentKind = "song" | "mix";

/** `GET /api/library`. Keyed objects use track ids as keys. Older databases omit `hints` and `isrcs`. */
export interface LibraryResponse {
  unassigned_links?: Record<string, ResourceLink[]>;
  offer_checks?: Record<string, OfferCheck[]>;
  tracks: Track[];
  modified: number;
  albums: Album[];
  research: Record<string, Research>;
  kinds: Record<string, ContentKind | null>;
  hints?: Record<string, string[]>;
  /** ISRCs per track, from file tags and research. */
  isrcs?: Record<string, string[]>;
  /** Shopping list in priority order. */
  procurement?: ProcurementItem[];
}

/** One shopping-list entry: exactly one of track or album. */
export interface ProcurementItem {
  id: number;
  track_id: number | null;
  album_id: number | null;
  position: number;
  added_at: string;
}

export type ProcurementTarget = { track_id: number } | { album_id: number };

/** `GET /api/sync`. All times are null before the first sync. */
export interface SyncStatus {
  attempted_at: string | null;
  /** The last sync that covered files and playlists. */
  succeeded_at: string | null;
  error: string | null;
  /** The last success is too long ago. */
  stale: boolean;
  issues: SyncIssue[];
}

export interface SyncIssue {
  id: number;
  kind: "unknown_file" | "lost_on_server";
  playlist: string;
  title: string;
  track_id: number | null;
  path: string | null;
  since: string;
}

/** `GET /api/tracks/{id}`: the library row plus all present paths and raw embedded tags. */
export interface TrackDetail extends Omit<Track, "playlists" | "placeholders"> {
  paths: string[];
  tags: Record<string, unknown>;
}

export interface OfferFormat {
  format: string;
  lossless: 0 | 1 | null;
  bit_depth: number | null;
  sample_rate_hz: number | null;
}

export interface OfferDetails {
  delivery: "physical" | "digital";
  price_type: "fixed" | "minimum" | "free" | "variable" | "unknown";
  price_minor: number | null;
  currency: string | null;
  confidence: "confirmed" | "probable";
  notes: string | null;
  formats: OfferFormat[];
  track_ids: number[];
}

export interface OfferCheck {
  provider: string;
  outcome: "found" | "no_match" | "error" | "review" | "rejected";
  reason: string;
  country: string | null;
  checked_at: string;
}
