<!-- Album browser: release groups with type and source filters. -->
<script lang="ts">
  import { albumTotal, ALBUM_SOURCES, filterAlbums, researchSummary } from "../../domain/albums";
  import type { Catalog } from "../../domain/catalog";
  import { useApp } from "../../state/app.svelte";
  import LinkButton from "../common/LinkButton.svelte";
  import PageHeading from "../common/PageHeading.svelte";
  import Select from "../common/Select.svelte";
  import AlbumTile from "./AlbumTile.svelte";

  let { catalog }: { catalog: Catalog } = $props();
  const app = useApp();

  const types = $derived(catalog.albumTypes.map((t): [string, string] => [t, t]));
  const type = $derived(catalog.albumTypes.includes(app.params.type ?? "") ? app.params.type! : "");
  const source = $derived(ALBUM_SOURCES.some(([k]) => k === app.params.source) ? app.params.source! : "");
  const visible = $derived(filterAlbums(catalog.albums, { type, source, query: app.params.q ?? "" }));

  const select = (changes: { type?: string; source?: string }) =>
    app.go("alben", { q: app.search, type, source, ...changes });
</script>

<section>
  <PageHeading title="Alben">
    <span class="text-sm text-zinc-400">{albumTotal(visible)}</span>
  </PageHeading>
  <div class="my-6 flex flex-wrap gap-2.5">
    <Select
      label="Alle Veröffentlichungen"
      class="sm:w-56"
      options={types}
      value={type}
      onchange={(value) => select({ type: value })}
    />
    <Select
      label="Alle Quellen"
      class="sm:w-56"
      options={ALBUM_SOURCES}
      value={source}
      onchange={(value) => select({ source: value })}
    />
    <LinkButton
      variant="accent"
      class="my-1.5 sm:my-0 sm:ml-auto"
      onclick={() => app.go("bibliothek", { research: "all" })}
      >{researchSummary(catalog.research.values())}</LinkButton
    >
  </div>
  <div
    class="grid grid-cols-2 gap-x-3 gap-y-6 sm:grid-cols-3 sm:gap-x-4 sm:gap-y-7 md:grid-cols-4 lg:grid-cols-5 xl:grid-cols-6"
  >
    {#each visible as album (album.id)}
      <AlbumTile {album} />
    {:else}
      <p>Keine passenden Alben.</p>
    {/each}
  </div>
</section>
