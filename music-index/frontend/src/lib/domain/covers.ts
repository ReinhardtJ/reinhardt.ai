import { albumCoverUrl, coverUrl } from "../api/client";
import type { Track } from "../api/types";
import type { AlbumView } from "./catalog";

/** Embedded cover thumbnail of a local track, if it has one. */
export const trackCover = (t: Track) => (t.present && t.has_cover && t.sha256 ? coverUrl(t.sha256) : undefined);

/** Offline imports can have embedded artwork before a release group is identified. */
export function albumCover(album: AlbumView) {
  if (album.group_mbid) return albumCoverUrl(album.group_mbid);
  const local = album.members.find(t => t.present && t.has_cover && t.sha256);
  return local && trackCover(local);
}
