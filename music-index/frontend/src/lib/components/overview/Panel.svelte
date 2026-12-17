<script lang="ts">
  import type { Snippet } from "svelte";
  import type { ClassValue } from "svelte/elements";

  let { children, class: className = "" }: { children: Snippet; class?: ClassValue } = $props();
</script>

<section
  class={[
    "min-w-0 rounded-2xl border border-zinc-800 bg-zinc-900 p-5 lg:p-6",
    className,
  ]}
>
  {@render children()}
</section>
