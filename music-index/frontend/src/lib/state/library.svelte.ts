import type { ApiClient } from "../api/client";
import type { Track, TrackDetail } from "../api/types";
import { buildCatalog, initialShelf, shuffledShelf, type Catalog } from "../domain/catalog";

export const LOADING_MESSAGE = "Index wird geladen …";
export const ERROR_MESSAGE = "Index konnte nicht geladen werden. Bitte erneut laden.";
/** The refresh button stays disabled a little longer, so its spin is visible. */
export const REFRESH_COOLDOWN_MS = 450;

/** The loaded catalog and its load status. */
export class LibraryState {
  catalog = $state.raw<Catalog | null>(null);
  /** Shown in place of the pages while there is nothing to show, or after a failed load. */
  status = $state<string | null>(LOADING_MESSAGE);
  refreshing = $state(false);
  shelf = $state.raw<Track[]>([]);
  #cooldown: ReturnType<typeof setTimeout> | undefined;

  constructor(private readonly api: ApiClient) {}

  /** Load the library. Resolves to true on success; errors are shown, not thrown. */
  async refresh(): Promise<boolean> {
    this.refreshing = true;
    clearTimeout(this.#cooldown);
    try {
      const catalog = buildCatalog(await this.api.library());
      this.catalog = catalog;
      this.shelf = initialShelf(catalog);
      this.status = null;
      return true;
    } catch (err) {
      console.error(err);
      this.status = ERROR_MESSAGE;
      return false;
    } finally {
      this.#cooldown = setTimeout(() => (this.refreshing = false), REFRESH_COOLDOWN_MS);
    }
  }

  shuffleShelf(seed?: number) {
    if (this.catalog) this.shelf = shuffledShelf(this.catalog, seed);
  }

  /** Paths and raw tags of a track's file. Rejects if the index changed in between. */
  async trackDetail(t: Track): Promise<TrackDetail> {
    const detail = await this.api.track(t.id);
    if (detail.sha256 !== t.sha256) throw new Error("Index changed");
    return detail;
  }
}
