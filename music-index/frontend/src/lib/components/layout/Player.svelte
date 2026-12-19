<script lang="ts">
  import Pause from "@lucide/svelte/icons/pause";
  import Play from "@lucide/svelte/icons/play";
  import Volume2 from "@lucide/svelte/icons/volume-2";
  import VolumeX from "@lucide/svelte/icons/volume-x";
  import { trackCover } from "../../domain/covers";
  import { useApp } from "../../state/app.svelte";
  import Art from "../common/Art.svelte";

  const { player } = useApp();
  let volume = $state(0.7);
  const action = $derived(player.playing ? "Pause" : "Abspielen");
</script>

<audio
  bind:this={player.audio}
  bind:volume
  onplay={() => (player.playing = true)}
  onpause={() => (player.playing = false)}
  onended={() => (player.playing = false)}
  onerror={() => player.fail()}
></audio>

{#if player.track}
  <section
    aria-label="Wiedergabe"
    class="sticky bottom-0 z-10 mt-auto border-t border-zinc-700 bg-zinc-900/95 pb-[env(safe-area-inset-bottom)] backdrop-blur-lg"
  >
    <div class="page-width flex items-center gap-3 py-3 sm:gap-4">
      <button
        type="button"
        class="grid size-11 shrink-0 place-items-center rounded-full bg-lime-300 text-zinc-950 hover:bg-lime-200"
        aria-label={action}
        title={action}
        onclick={() => player.toggle()}
      >
        {#if player.playing}<Pause fill="currentColor" />{:else}<Play fill="currentColor" />{/if}
      </button>
      <span class="hidden sm:block"><Art variant="row" src={trackCover(player.track)} /></span>
      <div class="min-w-0 flex-1 text-sm" role="status">
        <b class="block truncate font-semibold">{player.track.display_title}</b>
        {#if player.failed}
          <span class="text-xs text-orange-300">Wiedergabe fehlgeschlagen</span>
        {:else}
          <span class="block truncate text-xs text-zinc-400">{player.track.artist || "Interpret fehlt"}</span>
        {/if}
      </div>
      <label class="flex items-center gap-2 text-zinc-300">
        {#if volume === 0}<VolumeX />{:else}<Volume2 />{/if}
        <input
          type="range"
          min="0"
          max="1"
          step="0.01"
          bind:value={volume}
          aria-label="Lautstärke"
          aria-valuetext={Math.round(volume * 100) + " %"}
          class="h-10 w-20 cursor-pointer accent-lime-300 sm:w-32"
        />
      </label>
    </div>
  </section>
{/if}
