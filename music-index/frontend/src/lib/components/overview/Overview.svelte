<script lang="ts">
  import type { Catalog } from "../../domain/catalog";
  import AcquisitionPanel from "./AcquisitionPanel.svelte";
  import AvailabilityPanel from "./AvailabilityPanel.svelte";
  import CoveragePanel from "./CoveragePanel.svelte";
  import Hero from "./Hero.svelte";
  import QualityPanel from "./QualityPanel.svelte";
  import Shelf from "./Shelf.svelte";

  let { catalog }: { catalog: Catalog } = $props();
</script>

<section>
  <Hero {catalog} />
  <div
    class="mt-4 grid grid-cols-1 gap-3 sm:mt-5 sm:grid-cols-2 lg:grid-cols-3 xl:gap-4"
  >
    <AcquisitionPanel {catalog} />
    <AvailabilityPanel {catalog} />
    <CoveragePanel {catalog} />
    <QualityPanel {catalog} />
  </div>
  {#if catalog.local.length}
    <Shelf />
  {/if}
</section>
