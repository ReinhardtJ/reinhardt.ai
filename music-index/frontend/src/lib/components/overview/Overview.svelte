<script lang="ts">
  import type { Catalog } from "../../domain/catalog";
  import { useApp } from "../../state/app.svelte";
  import AcquisitionPanel from "./AcquisitionPanel.svelte";
  import AvailabilityPanel from "./AvailabilityPanel.svelte";
  import CoveragePanel from "./CoveragePanel.svelte";
  import Hero from "./Hero.svelte";
  import QualityPanel from "./QualityPanel.svelte";
  import Shelf from "./Shelf.svelte";
  import SyncPanel from "./SyncPanel.svelte";

  let { catalog }: { catalog: Catalog } = $props();
  const app = useApp();
</script>

<section>
  <Hero {catalog} />
  <div
    class="mt-4 grid grid-cols-1 gap-3 sm:mt-5 sm:grid-cols-2 lg:grid-cols-3 xl:gap-4"
  >
    {#if app.sync.status && app.sync.needsAttention}
      <SyncPanel {catalog} status={app.sync.status} />
    {/if}
    <AcquisitionPanel {catalog} />
    <AvailabilityPanel {catalog} />
    <CoveragePanel {catalog} />
    <QualityPanel {catalog} />
  </div>
  {#if catalog.local.length}
    <Shelf />
  {/if}
</section>
