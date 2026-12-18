<!-- One shopping-list entry: place, cover, title, cheapest offer and controls. -->
<script lang="ts">
  import { ChevronDown, ChevronUp, GripVertical, X } from "@lucide/svelte";
  import { albumCover, trackCover } from "../../domain/covers";
  import { display } from "../../domain/format";
  import { bestOffer, type ProcurementEntry } from "../../domain/procurement";
  import { useApp } from "../../state/app.svelte";
  import Art from "../common/Art.svelte";
  import SquareButton from "../common/SquareButton.svelte";

  let {
    entry,
    place,
    first,
    last,
    dragging,
    dropTarget,
    onmove,
    ondragstart,
    ondragover,
    ondrop,
    ondragend,
  }: {
    entry: ProcurementEntry;
    place: number;
    first: boolean;
    last: boolean;
    dragging: boolean;
    dropTarget: boolean;
    onmove: (offset: number) => void;
    ondragstart: () => void;
    ondragover: () => void;
    ondrop: () => void;
    ondragend: () => void;
  } = $props();
  const app = useApp();

  const view = $derived(
    entry.kind === "track"
      ? {
          title: entry.track.display_title,
          artist: display(entry.track.artist),
          cover: trackCover(entry.track),
          type: "Titel",
          offer: bestOffer(app.catalog?.acquisition.get(entry.track.id)?.links ?? []),
          open: () => app.openTrack(entry.track),
        }
      : {
          title: entry.album.title,
          artist: display(entry.album.artist),
          cover: albumCover(entry.album),
          type: "Album",
          offer: bestOffer(entry.album.acquisition.links),
          open: () => app.openAlbum(entry.album),
        },
  );
  const offer = $derived(
    view.offer ? view.offer.label + (view.offer.more ? ` · +${view.offer.more}` : "") : "Kein bestätigtes Angebot",
  );
</script>

<li
  class={[
    "flex items-center gap-2.5 border-b border-zinc-800 py-3 sm:gap-4 sm:px-3",
    dragging && "opacity-40",
    dropTarget && "bg-lime-300/5 shadow-[inset_0_2px_0_0_var(--color-lime-300)]",
  ]}
  draggable="true"
  ondragstart={(e) => {
    e.dataTransfer?.setData("text/plain", String(entry.id));
    if (e.dataTransfer) e.dataTransfer.effectAllowed = "move";
    ondragstart();
  }}
  ondragover={(e) => {
    e.preventDefault();
    ondragover();
  }}
  ondrop={(e) => {
    e.preventDefault();
    ondrop();
  }}
  {ondragend}
>
  <GripVertical class="hidden shrink-0 cursor-grab text-zinc-500 sm:block" aria-hidden="true" />
  <span class="w-6 shrink-0 text-right text-sm font-semibold text-zinc-400 tabular-nums">{place}</span>
  <Art variant="row" album={entry.kind === "album"} src={view.cover} />
  <button type="button" class="group min-w-0 flex-1 text-left" title={view.artist + " · " + view.title} onclick={view.open}>
    <b class="block truncate text-sm font-semibold text-white group-hover:text-lime-300">{view.title}</b>
    <small class="mt-0.5 block truncate text-xs text-zinc-400">
      {view.artist}<span class="sm:hidden">{" · " + view.type}</span>
    </small>
    <small class={["mt-0.5 block truncate text-xs md:hidden", view.offer ? "text-zinc-300" : "text-zinc-500"]}>{offer}</small>
  </button>
  <span class="hidden w-14 shrink-0 text-xs text-zinc-400 sm:block">{view.type}</span>
  <span class={["hidden w-56 shrink-0 truncate text-sm md:block", view.offer ? "text-zinc-300" : "text-zinc-500"]}>{offer}</span>
  <div class="flex shrink-0 gap-1.5">
    <SquareButton aria-label="Nach oben" disabled={first} class="disabled:opacity-30" onclick={() => onmove(-1)}>
      <ChevronUp />
    </SquareButton>
    <SquareButton aria-label="Nach unten" disabled={last} class="disabled:opacity-30" onclick={() => onmove(1)}>
      <ChevronDown />
    </SquareButton>
    <SquareButton aria-label="Von der Liste entfernen" onclick={() => app.procurement.remove(entry.id)}>
      <X />
    </SquareButton>
  </div>
</li>
