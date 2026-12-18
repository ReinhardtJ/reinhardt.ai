<script lang="ts">
  import { ChevronRight, ListOrdered } from "@lucide/svelte";
  import { trackCover } from "../../domain/covers";
  import { display, formatDuration } from "../../domain/format";
  import { audioLabel, type ListedTrack } from "../../domain/library";
  import { originLabel } from "../../domain/vocabulary";
  import { useApp } from "../../state/app.svelte";
  import Art from "../common/Art.svelte";
  import { TRACK_COLUMNS as col, TRACK_ROW } from "./grid";

  let { track }: { track: ListedTrack } = $props();
  const app = useApp();

  const subtitle = $derived(track.artist || "Interpret fehlt");
  const position = $derived(track.playlistPosition ? track.playlistPosition + ". " : "");
  const listed = $derived(app.procurement.placeOf({ track_id: track.id }));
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
      <b class="flex items-center gap-1.5 font-semibold group-hover:text-lime-300"
        ><span class="truncate">{position + track.display_title}</span>
        {#if listed}<ListOrdered class="size-3.5 shrink-0 text-lime-300" aria-label="Platz {listed} in der Beschaffung" />{/if}</b
      >
      <small class="mt-0.5 block truncate text-xs text-zinc-400">{subtitle}</small>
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
