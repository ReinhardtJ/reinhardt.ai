<script lang="ts">
  import { ChevronRight } from "@lucide/svelte";
  import { trackCover } from "../../domain/covers";
  import { display, formatDuration } from "../../domain/format";
  import { audioLabel, reviewIssue, type ListedTrack } from "../../domain/library";
  import { originLabel } from "../../domain/vocabulary";
  import { useApp } from "../../state/app.svelte";
  import Art from "../common/Art.svelte";
  import { TRACK_COLUMNS as col, TRACK_ROW } from "./grid";

  let { track }: { track: ListedTrack } = $props();
  const app = useApp();

  const subtitle = $derived(track.artist || "Interpret fehlt");
  const position = $derived(track.playlistPosition ? track.playlistPosition + ". " : "");
</script>

<button
  type="button"
  class={[TRACK_ROW, "group text-left text-sm text-zinc-300 hover:bg-zinc-900"]}
  title={subtitle + " · " + track.display_title}
  onclick={() => app.openTrack(track)}
>
  <span class={[col.title, "flex items-center gap-3 text-white"]}>
    <Art variant="row" src={trackCover(track)} />
    <span class="min-w-0">
      <b class="block truncate font-semibold group-hover:text-lime-300"
        >{position + track.display_title}</b
      >
      <small
        class={["mt-0.5 block truncate text-xs", track.review ? "text-orange-300" : "text-zinc-400"]}
        >{track.review ? reviewIssue(track) : subtitle}</small
      >
    </span>
  </span>
  <span class={col.album}>{display(track.album)}</span>
  <span class={col.audio}>{audioLabel(track)}</span>
  <span class={col.duration}>{formatDuration(track.duration_seconds)}</span>
  <span class={[col.file, track.present ? "text-lime-300" : "text-orange-300"]}
    >{track.present ? "Lokal" : "Fehlt"}</span
  >
  <span class={col.origin}>{originLabel(track.original)}</span>
  <ChevronRight class={[col.chevron, "text-zinc-400"]} />
</button>
