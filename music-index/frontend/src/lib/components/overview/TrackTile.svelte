<script lang="ts">
  import type { Track } from "../../api/types";
  import { trackCover } from "../../domain/covers";
  import { useApp } from "../../state/app.svelte";
  import Art from "../common/Art.svelte";

  let { track, class: className = "" }: { track: Track; class?: string } = $props();
  const app = useApp();
</script>

<button
  type="button"
  class={["group/tile block w-full min-w-0 text-left", className]}
  title={track.display_title}
  onclick={() => app.openTrack(track)}
>
  <Art variant="tile" src={trackCover(track)} />
  <b
    class="mt-2.5 block truncate text-sm font-semibold group-hover/tile:text-lime-300"
    >{track.display_title}</b
  >
  <small class="mt-0.5 block truncate text-xs text-zinc-400">{track.artist || "Interpret fehlt"}</small>
</button>
