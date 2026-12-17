<script lang="ts">
  import { formatNumber } from "../../domain/format";
  import { ringSegments, type QualityBucket } from "../../domain/quality";
  import { STROKE_CLASSES } from "../common/colors";

  let { buckets, total }: { buckets: QualityBucket[]; total: number } = $props();
  const segments = $derived(ringSegments(buckets, total));
</script>

<div
  class="relative aspect-square w-2/5 max-w-38 shrink-0 md:w-28 lg:w-2/5"
>
  <svg class="w-full -rotate-90" viewBox="0 0 120 120" aria-hidden="true">
    {#each segments as segment, i (i)}
      <circle
        cx="60"
        cy="60"
        r="52"
        fill="none"
        stroke-width="12"
        pathLength="100"
        class={STROKE_CLASSES[segment.color]}
        stroke-dasharray={segment.dasharray}
        stroke-dashoffset={segment.dashoffset}
      />
    {/each}
  </svg>
  <span class="absolute inset-0 grid place-content-center text-center text-xs text-zinc-400"
    ><b class="text-2xl tracking-tighter text-white xl:text-3xl"
      >{formatNumber(total)}</b
    >Titel</span
  >
</div>
