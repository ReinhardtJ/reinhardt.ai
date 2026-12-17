<script lang="ts">
  import type { Snippet } from "svelte";

  let { children }: { children: Snippet } = $props();
</script>

<h3 class="mt-6 mb-3 font-semibold">{@render children()}</h3>
