<!-- Modal side drawer. Its content comes from the drawer state; Escape and the backdrop close it. -->
<script lang="ts">
  import { X } from "@lucide/svelte";
  import { DRAWER_TITLES } from "../../state/drawer.svelte";
  import { useApp } from "../../state/app.svelte";
  import SquareButton from "../common/SquareButton.svelte";
  import AlbumDetails from "./AlbumDetails.svelte";
  import TagCoverage from "./TagCoverage.svelte";
  import TrackDetails from "./TrackDetails.svelte";

  const app = useApp();
  let dialog: HTMLDialogElement;

  $effect(() => {
    const content = app.drawer.content;
    if (!content) {
      if (dialog.open) dialog.close();
      return;
    }
    if (!dialog.open) dialog.showModal();
    dialog.scrollTop = 0;
  });

  /** Clicks on the backdrop land on the dialog itself, left of its box. */
  function closeOnBackdrop(event: MouseEvent) {
    if (event.target === dialog && event.clientX < dialog.getBoundingClientRect().left) {
      dialog.close();
    }
  }
</script>

<dialog
  bind:this={dialog}
  aria-labelledby="dialog-title"
  class="fixed inset-y-0 right-0 left-auto m-0 h-dvh max-h-dvh w-full max-w-xl overflow-y-auto border border-zinc-700 bg-zinc-900 text-zinc-100 backdrop:bg-black/60 backdrop:backdrop-blur-sm"
  onclose={() => app.drawer.close()}
  onclick={closeOnBackdrop}
>
  <div
    class="sticky top-0 z-10 flex items-center justify-between border-b border-zinc-800 bg-zinc-900 p-4 sm:px-6 sm:py-5"
  >
    <h2 id="dialog-title" class="text-lg font-semibold tracking-tight">{app.drawer.content ? DRAWER_TITLES[app.drawer.content.kind] : ""}</h2>
    <!-- svelte-ignore a11y_autofocus -->
    <SquareButton aria-label="Schließen" autofocus onclick={() => dialog.close()}><X /></SquareButton>
  </div>
  <div class="p-4 wrap-anywhere sm:p-6">
    {#if app.drawer.content?.kind === "track"}
      <TrackDetails track={app.drawer.content.track} />
    {:else if app.drawer.content?.kind === "album"}
      <AlbumDetails album={app.drawer.content.album} />
    {:else if app.drawer.content?.kind === "tags"}
      <TagCoverage />
    {/if}
  </div>
</dialog>
