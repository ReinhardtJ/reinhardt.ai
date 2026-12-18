<!-- Section heading in a drawer, optionally with its value on a smaller line below. -->
<script lang="ts">
  import type { Snippet } from "svelte";

  let { value, children }: { value?: string; children: Snippet } = $props();
</script>

<h3 class={["mt-6 font-semibold", value ? "mb-0.5" : "mb-3"]}>{@render children()}</h3>
{#if value}
  <p class="mb-3 text-sm text-zinc-300">{value}</p>
{/if}
