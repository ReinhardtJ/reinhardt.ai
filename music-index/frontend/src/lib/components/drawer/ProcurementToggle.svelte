<!-- Puts a track or album on the shopping list, or shows its place there with a way to remove it. -->
<script lang="ts">
  import { ListOrdered, ListPlus } from "@lucide/svelte";
  import type { ProcurementTarget } from "../../api/types";
  import { sameTarget } from "../../domain/procurement";
  import { useApp } from "../../state/app.svelte";
  import LinkButton from "../common/LinkButton.svelte";

  let { target }: { target: ProcurementTarget } = $props();
  const list = useApp().procurement;

  const place = $derived(list.placeOf(target));
  const entry = $derived(list.items.find((e) => sameTarget(e, target)));
</script>

<div class="mb-5 flex flex-wrap items-center gap-x-4 gap-y-2">
  {#if entry}
    <a href="#beschaffung" class="flex items-center gap-2 text-sm font-medium text-lime-300 hover:text-lime-200">
      <ListOrdered class="size-4" /> Platz {place} in der Beschaffung
    </a>
    <LinkButton onclick={() => list.remove(entry.id)}>Entfernen</LinkButton>
  {:else}
    <button
      type="button"
      class="flex items-center gap-2 rounded-lg border border-zinc-700 px-3 py-1.5 text-sm font-medium text-zinc-200 hover:border-lime-300 hover:text-lime-300 disabled:opacity-50"
      disabled={list.busy}
      onclick={() => list.add(target)}
    >
      <ListPlus class="size-4" /> Zur Beschaffung
    </button>
  {/if}
  {#if list.error}
    <span class="text-sm text-orange-300" role="alert">{list.error}</span>
  {/if}
</div>
