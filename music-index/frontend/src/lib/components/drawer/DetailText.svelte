<script lang="ts">
  import type { Snippet } from "svelte";

  let { warn = false, children }: { warn?: boolean; children: Snippet } = $props();
</script>

<p class={["my-1", warn ? "text-orange-300" : "text-zinc-400"]}>{@render children()}</p>
