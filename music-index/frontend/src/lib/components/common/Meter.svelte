<script lang="ts">
  import type { ClassValue } from "svelte/elements";

  let { value, total, class: className = "" }: { value: number; total: number; class?: ClassValue } =
    $props();
</script>

<progress
  class={[
    "block h-2 w-full appearance-none overflow-hidden rounded-full bg-zinc-700",
    "[&::-webkit-progress-bar]:bg-transparent [&::-webkit-progress-value]:rounded-full [&::-webkit-progress-value]:bg-lime-300 [&::-moz-progress-bar]:rounded-full [&::-moz-progress-bar]:bg-lime-300",
    className,
  ]}
  max={total || 1}
  {value}
  aria-hidden="true"
></progress>
