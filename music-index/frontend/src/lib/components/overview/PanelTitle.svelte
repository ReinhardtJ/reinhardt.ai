<script lang="ts">
  import type { Component, Snippet } from "svelte";

  let { icon: Icon, children }: { icon: Component<{ class?: string }>; children: Snippet } = $props();
</script>

<h2 class="flex items-center gap-2.5 text-lg font-semibold tracking-tight">
  <Icon class="size-5 text-zinc-400" />{@render children()}
</h2>
