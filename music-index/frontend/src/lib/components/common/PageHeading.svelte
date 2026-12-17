<script lang="ts">
  import type { Snippet } from "svelte";

  let { title, children }: { title: string; children: Snippet } = $props();
</script>

<div class="mt-4 flex items-center justify-between">
  <h1 class="text-3xl font-bold tracking-tighter sm:text-4xl">{title}</h1>
  {@render children()}
</div>
