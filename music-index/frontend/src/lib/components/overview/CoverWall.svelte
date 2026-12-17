<!-- Tilted wall of 32 album covers behind the hero text. -->
<script lang="ts">
  import { coverUrl } from "../../api/client";
  import type { Track } from "../../api/types";

  let { covers }: { covers: Track[] } = $props();

  const TILES = 32;
  const images = $derived(
    covers.length ? Array.from({ length: TILES }, (_, i) => coverUrl(covers[i % covers.length]!.sha256!)) : [],
  );
  let failed = $state<Record<string, true>>({});
</script>

<div
  class="absolute inset-0 -z-10 overflow-hidden opacity-60 mask-l-from-0% sm:left-2/5 sm:opacity-100 sm:mask-l-from-30% md:left-1/3 lg:left-1/4"
  aria-hidden="true"
>
  <div
    class="absolute top-1/2 right-2/5 grid w-max translate-x-1/2 -translate-y-1/2 -rotate-12 grid-cols-8 gap-2"
  >
    {#each images as src, i (i + src)}
      <img
        class={[
          "aspect-square size-28 rounded-lg object-cover shadow-md lg:size-32 xl:size-40",
          failed[src] && "invisible",
        ]}
        alt=""
        {src}
        onerror={() => (failed[src] = true)}
      />
    {/each}
  </div>
</div>
