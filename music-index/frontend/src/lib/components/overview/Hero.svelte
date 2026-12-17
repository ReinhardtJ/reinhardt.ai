<script lang="ts">
  import { ArrowRight, Clock, HardDrive, Music } from "@lucide/svelte";
  import { sum, type Catalog } from "../../domain/catalog";
  import { formatNumber, formatSize, formatTotalDuration } from "../../domain/format";
  import CoverWall from "./CoverWall.svelte";

  let { catalog }: { catalog: Catalog } = $props();

  const metrics = $derived([
    { icon: Music, label: formatNumber(catalog.tracks.length) + " Titel" },
    { icon: Clock, label: formatTotalDuration(sum(catalog.local, "duration_seconds")) },
    { icon: HardDrive, label: formatSize(sum(catalog.local, "size_bytes")) },
  ]);
</script>

<div
  class="relative isolate overflow-hidden rounded-2xl bg-zinc-900 bg-radial-[ellipse_at_38%_-20%] from-lime-900/50 to-transparent to-75% ring-1 ring-white/5 ring-inset sm:rounded-3xl"
>
  <CoverWall covers={catalog.covers} />
  <div
    class="w-fit px-5 py-7 sm:p-8 lg:px-12 lg:py-10"
  >
    <h1 class="text-3xl font-bold tracking-tighter sm:text-4xl xl:text-5xl">Meine Sammlung</h1>
    <div
      class="mt-3 mb-6 flex items-center gap-3 text-xs text-white sm:mt-4 sm:mb-7 sm:text-sm sm:text-zinc-300 lg:gap-5 lg:text-base"
    >
      {#each metrics as { icon: Icon, label } (label)}
        <span class="flex items-center gap-1 sm:gap-1.5"
          ><Icon class="size-3.5 text-zinc-400 sm:size-4" />{label}</span
        >
      {/each}
    </div>
    <a
      class="flex w-fit items-center gap-3 rounded-lg bg-lime-300 px-3.5 py-2.5 text-xs font-semibold text-lime-950 hover:bg-lime-200 sm:gap-4 sm:px-5 sm:py-3 sm:text-sm"
      href="#bibliothek"
      >Bibliothek öffnen <span class="flex items-center"><ArrowRight /></span></a
    >
  </div>
</div>
