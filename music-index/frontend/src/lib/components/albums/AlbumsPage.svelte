<!-- Album browser: release groups with type and source filters. -->
<script lang="ts">
  import { providers, sharedFilters } from "../../domain/acquisition";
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
  const shops = $derived(providers(catalog.albums.map(a => a.acquisition)));
  const provider = $derived(shops.some(([k]) => k === app.params.provider) ? app.params.provider! : "");
  const supply = $derived(Object.hasOwn(sharedFilters, app.params.supply ?? "")
    ? app.params.supply! : app.params.source === "offers" ? "available" : "");
  const visible = $derived(filterAlbums(catalog.albums, {
    type, source, supply, provider, query: app.params.q ?? "",
  }));

  const select = (changes: { type?: string; source?: string; provider?: string; supply?: string }) =>
    app.go("alben", { q: app.search, type, source, supply, provider, ...changes });
</script>

<section>
  <PageHeading title="Alben">
    <div class="flex flex-wrap items-center gap-3">
      {#if type || source || supply || provider}
        <LinkButton onclick={() => app.go("alben")}>Zurücksetzen</LinkButton>
      {/if}
      <span class="text-sm text-zinc-400" role="status">{albumTotal(visible)}</span>
    </div>
  </PageHeading>
  <div class="my-6 grid grid-cols-2 gap-2.5 md:grid-cols-4 xl:grid-cols-[repeat(4,minmax(0,1fr))_auto]">
    <Select
      label="Alle Albumtypen"
      options={types}
      highlight={!!type}
      value={type}
      onchange={(value) => select({ type: value })}
    />
    <Select
      label="Beschaffbarkeit"
      options={Object.entries(sharedFilters)}
      value={supply}
      highlight={!!supply}
      onchange={(value) => select({ supply: value })}
    />
    <Select
      label="Alle Anbieter"
      options={shops}
      value={provider}
      highlight={!!provider}
      onchange={(value) => select({ provider: value })}
    />
    <Select
      label="TIDAL"
      highlight={!!source}
      options={ALBUM_SOURCES}
      value={source}
      onchange={(value) => select({ source: value })}
    />
    <LinkButton
      variant="accent"
      class="col-span-full my-1.5 text-left text-xs sm:text-sm xl:col-span-1 xl:ml-2"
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
