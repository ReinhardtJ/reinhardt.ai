<script lang="ts">
  import { GAPS } from "../../domain/vocabulary";
  import { useApp } from "../../state/app.svelte";
  import CoverageBar from "../overview/CoverageBar.svelte";
  import DetailText from "./DetailText.svelte";

  const app = useApp();
</script>

<DetailText
  >Basis-Tags sind Titel, Interpret und Album. Die Balken zeigen, wie viele lokale Titel die Angaben
  enthalten. Ein Klick zeigt die Lücken.</DetailText
>
<div>
  {#each GAPS as gap (gap.key)}
    <CoverageBar {gap} local={app.catalog?.local ?? []} detailed />
  {/each}
</div>
