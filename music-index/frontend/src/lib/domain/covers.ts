import { albumCoverUrl, coverUrl } from "../api/client";
import type { Track } from "../api/types";
import type { AlbumView } from "./catalog";

/** Embedded cover thumbnail of a local track, if it has one. */
export const trackCover = (t: Track) => (t.present && t.has_cover && t.sha256 ? coverUrl(t.sha256) : undefined);

/** Stored cover of an album group, if it is linked to MusicBrainz. */
export const albumCover = (a: AlbumView) => (a.group_mbid ? albumCoverUrl(a.group_mbid) : undefined);
