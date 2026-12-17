<script lang="ts">
  import { ChevronRight, Tag } from "@lucide/svelte";
  import type { Catalog } from "../../domain/catalog";
  import { gap, OVERVIEW_GAPS } from "../../domain/vocabulary";
  import { useApp } from "../../state/app.svelte";
  import LinkButton from "../common/LinkButton.svelte";
  import CoverageBar from "./CoverageBar.svelte";
  import Panel from "./Panel.svelte";
  import PanelTitle from "./PanelTitle.svelte";

  let { catalog }: { catalog: Catalog } = $props();
  const app = useApp();
</script>

<Panel>
  <div class="flex items-center justify-between">
    <PanelTitle icon={Tag}>Tag-Abdeckung</PanelTitle>
    <LinkButton onclick={() => app.openTagCoverage()}
      >Details <span class="flex items-center"><ChevronRight /></span></LinkButton
    >
  </div>
  <div class="mt-4 grid gap-0.5">
    {#each OVERVIEW_GAPS as key (key)}
      <CoverageBar gap={gap(key)!} local={catalog.local} />
    {/each}
  </div>
</Panel>
