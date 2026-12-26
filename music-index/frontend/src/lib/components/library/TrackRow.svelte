<script lang="ts">
  import ChevronRight from "@lucide/svelte/icons/chevron-right";
  import ListOrdered from "@lucide/svelte/icons/list-ordered";
  import Pause from "@lucide/svelte/icons/pause";
  import Play from "@lucide/svelte/icons/play";
  import { trackCover } from "../../domain/covers";
  import { display, formatDuration } from "../../domain/format";
  import { audioLabel, type ListedTrack } from "../../domain/library";
  import { useApp } from "../../state/app.svelte";
  import { playable } from "../../state/player.svelte";
  import Art from "../common/Art.svelte";
  import OriginalStatus from "../common/OriginalStatus.svelte";
  import { TRACK_COLUMNS as col, TRACK_ROW } from "./grid";

  let { track }: { track: ListedTrack } = $props();
  const app = useApp();

  const subtitle = $derived(track.artist || "Interpret fehlt");
  const position = $derived(track.playlistPosition ? track.playlistPosition + ". " : "");
  const listed = $derived(app.procurement.placeOf({ track_id: track.id }));
  const current = $derived(app.player.track?.sha256 === track.sha256);
  const playing = $derived(current && app.player.playing);
  const action = $derived((playing ? "Pausieren" : "Abspielen") + " · " + track.display_title);
</script>

<div class={[TRACK_ROW, "group relative text-sm text-zinc-300 hover:bg-zinc-900"]}>
  <div class={[col.title, "flex items-center gap-3 text-white"]}>
    {#if playable(track)}
      <button
        type="button"
        class="group/cover relative z-1 shrink-0 rounded-md"
        title={action}
        aria-label={action}
        onclick={() => app.player.toggle(track)}
      >
        <Art variant="row" src={trackCover(track)} />
        <span class={[
          "absolute inset-0 grid place-items-center rounded-md bg-black/65 text-lime-300",
          !current && "opacity-0 group-hover/cover:opacity-100 group-focus-visible/cover:opacity-100 pointer-coarse:opacity-100",
        ]}>
          {#if playing}<Pause fill="currentColor" />{:else}<Play fill="currentColor" />{/if}
        </span>
      </button>
    {:else}
      <Art variant="row" src={trackCover(track)} />
    {/if}
    <!-- Extend the details button across the row, underneath the cover and status controls. -->
    <button
      type="button"
      class="min-w-0 text-left after:absolute after:inset-0"
      title={subtitle + " · " + track.display_title}
      onclick={() => app.openTrack(track)}
    >
      <b class={["flex items-center gap-1.5 font-semibold group-hover:text-lime-300", current && "text-lime-300"]}
        ><span class="truncate">{position + track.display_title}</span>
        {#if listed}<ListOrdered class="size-3.5 shrink-0 text-lime-300" aria-label="Platz {listed} in der Beschaffung" />{/if}</b
      >
      <small class="mt-0.5 block truncate text-xs text-zinc-400">{subtitle}{track.play_count ? ` · ${track.play_count}× gehört` : ""}</small>
    </button>
  </div>
  <span class={col.album}>{display(track.album)}</span>
  <span class={col.audio}>{audioLabel(track)}</span>
  <span class={col.duration}>{formatDuration(track.duration_seconds)}</span>
  <span class={[col.file, track.present ? "text-lime-300" : "text-orange-300"]}
    >{track.present ? "Lokal" : "Fehlt"}</span
  >
  <div class={col.origin}><OriginalStatus {track} /></div>
  <ChevronRight class={[col.chevron, "text-zinc-400"]} />
</div>
