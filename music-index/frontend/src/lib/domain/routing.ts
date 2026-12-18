export type Page = "uebersicht" | "bibliothek" | "alben" | "beschaffung";
export type Params = Record<string, string>;

export const PAGE_NAMES: Record<Page, string> = {
  uebersicht: "Übersicht",
  bibliothek: "Bibliothek",
  alben: "Alben",
  beschaffung: "Beschaffung",
};

const isPage = (value: string): value is Page => Object.hasOwn(PAGE_NAMES, value);

/** Mix formats that were separate filters before they were combined. */
const LEGACY_MIX_KINDS = ["radio_show", "dj_mix", "album_mix", "live_set"];

export function parseHash(hash: string): { page: Page; params: Params } {
  const [target = "", query] = hash.replace(/^#/, "").split("?");
  const params = Object.fromEntries(new URLSearchParams(query));
  if (LEGACY_MIX_KINDS.includes(params.kind ?? "")) params.kind = "mix";
  return { page: isPage(target) ? target : "uebersicht", params };
}

/** Hash for a page, dropping empty parameters. */
export function hashFor(page: Page, params: Params = {}) {
  const suffix = new URLSearchParams(Object.entries(params).filter(([, v]) => v)).toString();
  return "#" + page + (suffix ? "?" + suffix : "");
}
