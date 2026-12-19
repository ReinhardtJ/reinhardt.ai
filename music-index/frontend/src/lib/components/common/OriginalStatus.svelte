<script lang="ts">
  import type { Origin, Track } from "../../api/types";
  import { ORIGIN_LABELS, originLabel } from "../../domain/vocabulary";
  import { useApp } from "../../state/app.svelte";

  let { track }: { track: Track } = $props();
  const { library } = useApp();
  // Playlist rows may be copies. Always read the current file status from the catalog.
  const original = $derived(library.catalog?.byId.get(track.id)?.original ?? track.original);
  const pending = $derived(library.savingOriginal.get(track.id));
  const error = $derived(library.originalErrors.get(track.id));
  const value = $derived(pending ?? original);
</script>

{#if track.present && track.sha256 && value && !track.multiple_versions}
  <select
    class={[
      "relative z-1 h-9 w-full max-w-40 cursor-pointer rounded-lg border border-zinc-700 bg-zinc-900 px-1.5 text-xs sm:px-2 sm:text-sm",
      "hover:border-zinc-500 disabled:cursor-wait disabled:opacity-60",
      value === "yes" ? "text-lime-300" : value === "no" ? "text-purple-300" : "text-zinc-300",
    ]}
    aria-label={"Originalstatus · " + track.display_title}
    aria-busy={!!pending}
    disabled={!!pending || library.refreshing}
    {value}
    onchange={(event) => library.setOriginal(track.id, event.currentTarget.value as Origin)}
  >
    {#each Object.entries(ORIGIN_LABELS) as [key, label]}
      <option value={key}>{label}</option>
    {/each}
  </select>
  {#if error}
    <span role="alert" class="mt-1 block text-xs text-orange-300">{error}</span>
  {/if}
{:else}
  <span class="text-zinc-400">{originLabel(original)}</span>
  {#if track.multiple_versions}
    <span class="block text-xs text-zinc-400">Mehrere Versionen</span>
  {/if}
{/if}
