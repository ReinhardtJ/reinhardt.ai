import { SvelteMap } from "svelte/reactivity";
import type { ApiClient } from "../api/client";
import type { Origin, Track, TrackDetail } from "../api/types";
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
  readonly savingOriginal = new SvelteMap<number, Origin>();
  readonly originalErrors = new SvelteMap<number, string>();
  #cooldown: ReturnType<typeof setTimeout> | undefined;

  constructor(private readonly api: ApiClient) {}

  /** Load the library. Resolves to true on success; errors are shown, not thrown. */
  async refresh(): Promise<boolean> {
    this.refreshing = true;
    clearTimeout(this.#cooldown);
    try {
      const catalog = buildCatalog(await this.api.library());
      this.catalog = catalog;
      this.originalErrors.clear();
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

  async setOriginal(id: number, original: Origin) {
    const track = this.catalog?.byId.get(id);
    if (!track?.present || !track.sha256 || !track.original || track.multiple_versions) return;
    if (track.original === original || this.savingOriginal.has(id)) return;

    this.savingOriginal.set(id, original);
    this.originalErrors.delete(id);
    try {
      const saved = await this.api.setOriginal(id, {
        sha256: track.sha256, previous: track.original, original,
      });
      const catalog = this.catalog;
      if (!catalog || catalog.byId.get(id) !== track) return;
      // All catalog indexes share this track. Invalidate filters and counts without reloading.
      track.original = saved.original;
      this.catalog = { ...catalog, modified: Math.max(catalog.modified, saved.modified) };
    } catch {
      this.originalErrors.set(id, "Nicht gespeichert. Bitte Index neu laden.");
    } finally {
      this.savingOriginal.delete(id);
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
