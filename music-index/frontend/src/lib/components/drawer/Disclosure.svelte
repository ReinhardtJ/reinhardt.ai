<script lang="ts">
  import type { Snippet } from "svelte";

  let { summary, children }: { summary: string; children: Snippet } = $props();
</script>

<details>
  <summary class="mt-6 mb-3 font-semibold">{summary}</summary>
  {@render children()}
</details>
