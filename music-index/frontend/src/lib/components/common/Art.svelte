<!-- Square cover with a music note behind it. A missing or broken image leaves the note. -->
<script lang="ts">
  import Music from "@lucide/svelte/icons/music";

  type Variant = "tile" | "row" | "intro" | "entry";
  let {
    src,
    variant,
    album = false,
    lazy = true,
  }: { src: string | undefined; variant: Variant; album?: boolean; lazy?: boolean } = $props();

  let failedSrc = $state<string>();
  const visible = $derived(src && src !== failedSrc);

  const size = { tile: "", row: "w-11", intro: "w-1/4", entry: "" };
</script>

<span
  class={[
    "relative grid aspect-square shrink-0 place-items-center overflow-hidden",
    variant === "row" ? "rounded-md" : "rounded-lg",
    album ? "bg-linear-140 from-zinc-700 to-zinc-800" : "bg-zinc-800",
    album && variant !== "entry" ? "text-lime-300" : "text-zinc-400",
    size[variant],
  ]}
>
  <Music class={album && variant === "tile" ? "size-1/4" : ""} />
  {#if visible}
    <img
      class="absolute inset-0 size-full object-cover transition-transform duration-200 group-hover/tile:scale-105"
      alt=""
      loading={lazy ? "lazy" : undefined}
      {src}
      onerror={() => (failedSrc = src)}
    />
  {/if}
</span>
