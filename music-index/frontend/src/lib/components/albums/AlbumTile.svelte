<script lang="ts">
  import { albumTileMeta } from "../../domain/albums";
  import type { AlbumView } from "../../domain/catalog";
  import { albumCover } from "../../domain/covers";
  import { display } from "../../domain/format";
  import { useApp } from "../../state/app.svelte";
  import { ListOrdered } from "@lucide/svelte";
  import Art from "../common/Art.svelte";

  let { album }: { album: AlbumView } = $props();
  const app = useApp();
  const listed = $derived(app.procurement.placeOf({ album_id: album.id }));
</script>

<button
  type="button"
  class="group/tile block w-full min-w-0 self-start text-left"
  title={album.title + " · " + album.artist}
  onclick={() => app.openAlbum(album)}
>
  <Art variant="tile" album src={albumCover(album)} />
  <b class="mt-2.5 flex items-center gap-1.5 text-sm font-semibold group-hover/tile:text-lime-300"
    ><span class="truncate">{display(album.title)}</span>
    {#if listed}<ListOrdered class="size-3.5 shrink-0 text-lime-300" aria-label="Platz {listed} in der Beschaffung" />{/if}</b
  >
  <small class="mt-0.5 block truncate text-xs text-zinc-400">{display(album.artist)}</small>
  <small class="mt-1.5 block truncate text-xs text-zinc-300">{albumTileMeta(album)}</small>
</button>
