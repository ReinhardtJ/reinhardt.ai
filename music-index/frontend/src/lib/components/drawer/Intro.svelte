<!-- Cover, title and two lines of context at the top of a drawer. -->
<script lang="ts">
  import Art from "../common/Art.svelte";
  import DetailText from "./DetailText.svelte";

  let {
    src,
    album = false,
    title,
    lines,
  }: { src: string | undefined; album?: boolean; title: string; lines: string[] } = $props();
</script>

<div class="mb-5 flex items-center gap-5">
  <Art variant="intro" {album} {src} />
  <div>
    <h2 class="mb-1.5 text-xl/tight font-semibold tracking-tight">{title}</h2>
    {#each lines as line, i (i)}
      <DetailText>{line}</DetailText>
    {/each}
  </div>
</div>
