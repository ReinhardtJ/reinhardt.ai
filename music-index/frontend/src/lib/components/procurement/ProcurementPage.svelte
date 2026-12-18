<!-- Shopping list: tracks and albums to buy, in priority order. Drag rows or use the arrows to reorder. -->
<script lang="ts">
  import type { Catalog } from "../../domain/catalog";
  import { formatNumber } from "../../domain/format";
  import { resolveEntries } from "../../domain/procurement";
  import { useApp } from "../../state/app.svelte";
  import PageHeading from "../common/PageHeading.svelte";
  import ProcurementRow from "./ProcurementRow.svelte";

  let { catalog }: { catalog: Catalog } = $props();
  const app = useApp();
  const list = app.procurement;

  const entries = $derived(resolveEntries(list.items, catalog));
  let dragged = $state<number | null>(null);
  let target = $state<number | null>(null);

  /** Index in the stored list, which may hold entries the catalog no longer shows. */
  const indexOf = (id: number) => list.items.findIndex((e) => e.id === id);

  function drop(id: number) {
    if (dragged !== null && dragged !== id) list.move(dragged, indexOf(id));
    dragged = target = null;
  }
</script>

<section>
  <PageHeading title="Beschaffung">
    <span class="text-zinc-400" role="status">{formatNumber(entries.length)} Einträge</span>
  </PageHeading>
  <p class="mt-2.5 text-zinc-400">
    Was du als Nächstes kaufen willst, wichtigstes zuerst. Titel und Alben fügst du in ihren Details hinzu.
  </p>
  {#if list.error}
    <p class="mt-4 rounded-lg border border-orange-300/30 bg-orange-300/10 px-4 py-3 text-sm text-orange-200" role="alert">
      {list.error}
    </p>
  {/if}
  {#if entries.length}
    <ol class="mt-6 border-t border-zinc-800">
      {#each entries as entry, i (entry.id)}
        <ProcurementRow
          {entry}
          place={i + 1}
          first={i === 0}
          last={i === entries.length - 1}
          dragging={dragged === entry.id}
          dropTarget={target === entry.id && dragged !== entry.id}
          onmove={(offset) => list.move(entry.id, indexOf(entry.id) + offset)}
          ondragstart={() => (dragged = entry.id)}
          ondragover={() => (target = entry.id)}
          ondrop={() => drop(entry.id)}
          ondragend={() => (dragged = target = null)}
        />
      {/each}
    </ol>
  {:else}
    <div class="mt-6 rounded-xl border border-dashed border-zinc-700 px-6 py-14 text-center text-zinc-400">
      Die Liste ist leer. Öffne einen Titel oder ein Album und wähle „Zur Beschaffung“.
    </div>
  {/if}
</section>
