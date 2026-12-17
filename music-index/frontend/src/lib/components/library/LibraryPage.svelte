<!-- Library and review list: filters, column header and one row per track. -->
<script lang="ts">
  import type { Catalog } from "../../domain/catalog";
  import { formatNumber } from "../../domain/format";
  import { filterControls, listTracks } from "../../domain/library";
  import { PAGE_NAMES, type Page } from "../../domain/routing";
  import { useApp } from "../../state/app.svelte";
  import LinkButton from "../common/LinkButton.svelte";
  import PageHeading from "../common/PageHeading.svelte";
  import FilterBar from "./FilterBar.svelte";
  import TrackRow from "./TrackRow.svelte";
  import TrackColumns from "./TrackColumns.svelte";

  let { catalog, page }: { catalog: Catalog; page: Page } = $props();
  const app = useApp();

  const filtering = $derived(filterControls(catalog, app.params));
  const rows = $derived(listTracks(catalog, page, filtering.filters));
</script>

<section>
  <PageHeading title={PAGE_NAMES[page]}>
    <span class="text-zinc-400" role="status">{formatNumber(rows.length)} Titel</span>
  </PageHeading>
  {#if page === "pruefliste"}
    <p class="mt-2.5 text-zinc-400">Fehlende Titel, Interpreten oder Alben, Platzhalter und Lesefehler.</p>
  {/if}
  <FilterBar
    controls={filtering.controls}
    active={filtering.active}
    onchange={(key, value) => app.go(page, { ...filtering.filters, [key]: value })}
    onreset={() => app.go(page)}
  />
  <TrackColumns />
  <div>
    {#each rows as track (track.id + ":" + (track.playlistPosition ?? ""))}
      <TrackRow {track} />
    {/each}
  </div>
  {#if !rows.length}
    <div class="py-20 text-center text-zinc-400">
      <h2 class="flex justify-center text-lg font-semibold tracking-tight">Keine Treffer</h2>
      <LinkButton class="mx-auto my-4" onclick={() => app.go("bibliothek")}
        >Alle Titel anzeigen</LinkButton
      >
    </div>
  {/if}
</section>
