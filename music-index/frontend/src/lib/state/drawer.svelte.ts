import type { Track } from "../api/types";
import type { AlbumView } from "../domain/catalog";

export type DrawerContent =
  | { kind: "track"; track: Track }
  | { kind: "album"; album: AlbumView }
  | { kind: "tags" };

export const DRAWER_TITLES: Record<DrawerContent["kind"], string> = {
  track: "Titeldetails",
  album: "Albumdetails",
  tags: "Tag-Abdeckung",
};

/** The side drawer shows one thing at a time; opening another replaces it. */
export class DrawerState {
  content = $state.raw<DrawerContent | null>(null);

  get open() {
    return this.content !== null;
  }
  show(content: DrawerContent) {
    this.content = content;
  }
  close() {
    this.content = null;
  }
}
