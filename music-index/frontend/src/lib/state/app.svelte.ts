import { getContext, tick } from "svelte";
import type { ApiClient } from "../api/client";
import type { Track } from "../api/types";
import type { AlbumView } from "../domain/catalog";
import { hashFor, PAGE_NAMES, parseHash, type Page, type Params } from "../domain/routing";
import { DrawerState } from "./drawer.svelte";
import { LibraryState } from "./library.svelte";
import { PlayerState } from "./player.svelte";
import { ProcurementState } from "./procurement.svelte";
import { SyncState } from "./sync.svelte";

/** The browser features the app uses, replaceable in tests. */
export interface Browser {
  location: Pick<Location, "hash">;
  history: Pick<History, "pushState" | "replaceState">;
  document: Pick<Document, "title">;
  scrollToTop(): void;
}

const browser = (): Browser => ({
  location: window.location,
  history: window.history,
  document,
  scrollToTop: () => window.scrollTo(0, 0),
});

/**
 * Application state: the library, the shopping list, the current page with its URL parameters,
 * the search box and the drawer. The URL hash is the source of truth for page and filters.
 */
export class MusicIndexApp {
  readonly library: LibraryState;
  readonly procurement: ProcurementState;
  readonly sync: SyncState;
  readonly drawer = new DrawerState();
  readonly player = new PlayerState();
  /** Set once the library is loaded and the hash was applied. */
  page = $state<Page | null>(null);
  params = $state.raw<Params>({});
  search = $state("");

  constructor(
    api: ApiClient,
    private readonly env: Browser = browser(),
  ) {
    this.library = new LibraryState(api);
    this.procurement = new ProcurementState(api);
    this.sync = new SyncState(api);
  }

  get catalog() {
    return this.library.catalog;
  }

  async refresh() {
    void this.sync.refresh();
    if (!(await this.library.refresh())) return;
    this.procurement.reset(this.library.catalog!.procurement);
    this.route();
  }

  /** Apply the current hash. Does nothing before the first successful load. */
  route() {
    if (!this.library.catalog) return;
    this.drawer.close();
    const { page, params } = parseHash(this.env.location.hash);
    this.page = page;
    this.params = params;
    this.search = params.q ?? "";
    this.env.document.title = PAGE_NAMES[page] + " · Musikindex";
    this.#scrollToTop();
  }

  go(page: Page, params: Params = {}) {
    this.drawer.close();
    const hash = hashFor(page, params);
    if (this.env.location.hash === hash) this.route();
    else this.env.location.hash = hash;
  }

  /** Search from the header: from the overview it opens the library, elsewhere it filters in place. */
  setSearch(value: string) {
    this.search = value;
    if (!this.page) return;
    if (this.page === "uebersicht") {
      this.env.history.pushState(null, "", hashFor("bibliothek", { q: value }));
      this.route();
    } else {
      this.params = { ...this.params, q: value };
      this.env.history.replaceState(null, "", hashFor(this.page, this.params));
      this.#scrollToTop();
    }
  }

  openTrack(track: Track) {
    this.drawer.show({ kind: "track", track });
  }
  openAlbum(album: AlbumView) {
    this.drawer.show({ kind: "album", album });
  }
  openTagCoverage() {
    this.drawer.show({ kind: "tags" });
  }

  async #scrollToTop() {
    await tick();
    this.env.scrollToTop();
  }
}

const KEY = Symbol("music-index");
/** Context for `mount` or `render`, so every component can reach the app state. */
export const appContext = (app: MusicIndexApp) => new Map([[KEY, app]]);
export const useApp = () => getContext<MusicIndexApp>(KEY);
