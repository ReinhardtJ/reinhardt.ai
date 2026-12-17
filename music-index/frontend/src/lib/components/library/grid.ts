/** Shared layout of the column header and the track rows, mobile first. */
export const TRACK_ROW = "flex w-full items-center gap-2.5 border-b border-zinc-800 py-3 sm:px-3 lg:gap-4";

export const TRACK_COLUMNS = {
  title: "min-w-0 flex-2",
  album: "hidden min-w-0 flex-1 truncate lg:block",
  audio: "hidden w-28 shrink-0 sm:block",
  duration: "hidden w-12 shrink-0 md:block",
  file: "hidden w-16 shrink-0 md:block",
  origin: "hidden w-24 shrink-0 md:block",
  chevron: "size-4 shrink-0",
};
