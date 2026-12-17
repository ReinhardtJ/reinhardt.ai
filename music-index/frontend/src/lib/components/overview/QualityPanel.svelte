<script lang="ts">
  import { AudioLines } from "@lucide/svelte";
  import type { Catalog } from "../../domain/catalog";
  import { useApp } from "../../state/app.svelte";
  import Dot from "../common/Dot.svelte";
  import Panel from "./Panel.svelte";
  import PanelTitle from "./PanelTitle.svelte";
  import QualityRing from "./QualityRing.svelte";

  let { catalog }: { catalog: Catalog } = $props();
  const app = useApp();
</script>

<Panel class="sm:col-span-2 md:flex md:items-center md:gap-8 lg:col-span-1 lg:block">
  <PanelTitle icon={AudioLines}>Audioqualität</PanelTitle>
  <div
    class="mt-4 flex items-center justify-between gap-6 md:mt-0 md:flex-1 md:gap-8 lg:mt-4 lg:min-h-40 lg:gap-6"
  >
    {#if catalog.local.length}
      <QualityRing buckets={catalog.quality} total={catalog.local.length} />
      <div
        class="flex-1 sm:grid sm:grid-cols-2 sm:gap-x-6 lg:block"
      >
        {#each catalog.quality as bucket (bucket.key)}
          <button
            type="button"
            class="flex min-h-8 w-full items-center gap-2 text-sm whitespace-nowrap text-zinc-300 hover:text-lime-300"
            onclick={() => app.go("bibliothek", { quality: bucket.key })}
          >
            <Dot color={bucket.color} />{bucket.label}<b class="ml-auto font-medium text-zinc-200"
              >{bucket.count}</b
            >
          </button>
        {/each}
      </div>
    {:else}
      Keine lokalen Dateien
    {/if}
  </div>
</Panel>
