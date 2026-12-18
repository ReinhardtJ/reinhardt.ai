import { expect, it } from "vitest";
import type { AlbumView } from "./catalog";
import { albumCover } from "./covers";

it("uses the first local embedded cover until a release group is linked", () => {
  const album = {
    members: [
      { present: false, has_cover: true, sha256: "missing" },
      { present: true, has_cover: true, sha256: "present" },
    ],
  } as AlbumView;
  expect(albumCover(album)).toBe("/api/covers/present");
  expect(albumCover({ ...album, group_mbid: "group" })).toBe("/api/album-covers/group");
  expect(albumCover({ ...album, members: [] })).toBeUndefined();
});
