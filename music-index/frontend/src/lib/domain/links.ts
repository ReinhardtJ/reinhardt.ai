import type { ResourceLink } from "../api/types";
import { LINK_KINDS } from "./vocabulary";

/** Only https links become clickable. Anything else is shown as text. */
export const safeHref = (url: string | null | undefined) => (url?.startsWith("https://") ? url : undefined);

export const musicBrainz = {
  recording: (mbid: string) => "https://musicbrainz.org/recording/" + mbid,
  release: (mbid: string) => "https://musicbrainz.org/release/" + mbid,
  releaseGroup: (mbid: string) => "https://musicbrainz.org/release-group/" + mbid,
};

export function linkLabel(link: ResourceLink, prefix = "") {
  const note = link.status === "uncertain" ? (link.country ? " · unsicher" : " · Region ungeprüft") : "";
  return prefix + link.provider + " · " + LINK_KINDS[link.kind] + note;
}

export const linkTitle = (link: ResourceLink) => "Quelle " + link.source + " · " + link.checked_at;
