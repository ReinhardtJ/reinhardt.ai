<!-- A clickable line in a drawer: a lead (number or cover), a title with optional caption and a chevron. -->
<script lang="ts">
  import { ChevronRight } from "@lucide/svelte";
  import type { Snippet } from "svelte";

  let {
    title,
    caption,
    onclick,
    lead,
  }: { title: string; caption?: string; onclick: () => void; lead: Snippet } = $props();
</script>

<button
  type="button"
  class="group flex w-full items-center gap-3.5 border-b border-zinc-800 py-2.5 text-left text-sm hover:text-lime-300"
  {onclick}
>
  <span class="w-11 shrink-0">{@render lead()}</span>
  <span class="min-w-0 flex-1">
    <b class="block">{title}</b>
    {#if caption}
      <small class="block text-xs text-zinc-400">{caption}</small>
    {/if}
  </span>
  <ChevronRight class="size-5 shrink-0" />
</button>
