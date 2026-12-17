<script lang="ts">
  import { Folder } from "@lucide/svelte";
  import type { Origin } from "../../api/types";
  import type { Catalog } from "../../domain/catalog";
  import { formatNumber, formatPercent } from "../../domain/format";
  import type { ChartColor } from "../../domain/quality";
  import { useApp } from "../../state/app.svelte";
  import Dot from "../common/Dot.svelte";
  import Meter from "../common/Meter.svelte";
  import Panel from "./Panel.svelte";
  import PanelTitle from "./PanelTitle.svelte";

  let { catalog }: { catalog: Catalog } = $props();
  const app = useApp();

  const ORIGINS: [Origin, string, ChartColor][] = [
    ["yes", "Bestätigte Originale", "lime"],
    ["no", "Keine Originale", "purple"],
    ["unknown", "Herkunft ungeklärt", "gray"],
  ];
  const local = $derived(catalog.local.length);
  const total = $derived(catalog.tracks.length);
</script>

<Panel>
  <PanelTitle icon={Folder}>Verfügbarkeit</PanelTitle>
  <div>
    <button
      type="button"
      class="mt-5 flex w-full items-center gap-2 text-sm text-zinc-400 hover:text-lime-300"
      onclick={() => app.go("bibliothek", { file: "local" })}
    >
      <b class="text-3xl tracking-tighter text-white">{formatNumber(local)}</b>
      von {formatNumber(total)} lokal
      <strong class="ml-auto font-medium text-lime-300">{formatPercent(local, total)}</strong>
    </button>
    <Meter class="mt-3 mb-5" value={local} {total} />
    {#each ORIGINS as [key, name, color] (key)}
      <button
        type="button"
        class="flex min-h-8 w-full items-center gap-2.5 text-sm text-zinc-300 hover:text-lime-300"
        onclick={() => app.go("bibliothek", { original: key })}
      >
        <Dot {color} />{name}<b class="ml-auto font-medium text-zinc-200"
          >{catalog.local.filter((t) => t.original === key).length}</b
        >
      </button>
    {/each}
  </div>
</Panel>
