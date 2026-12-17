<script lang="ts">
  import { albumTileMeta } from "../../domain/albums";
  import type { AlbumView } from "../../domain/catalog";
  import { albumCover } from "../../domain/covers";
  import { display } from "../../domain/format";
  import { useApp } from "../../state/app.svelte";
  import Art from "../common/Art.svelte";

  let { album }: { album: AlbumView } = $props();
  const app = useApp();
</script>

<button
  type="button"
  class="group/tile block w-full min-w-0 self-start text-left"
  title={album.title + " · " + album.artist}
  onclick={() => app.openAlbum(album)}
>
  <Art variant="tile" album src={albumCover(album)} />
  <b class="mt-2.5 block truncate text-sm font-semibold group-hover/tile:text-lime-300"
    >{display(album.title)}</b
  >
  <small class="mt-0.5 block truncate text-xs text-zinc-400">{display(album.artist)}</small>
  <small class="mt-1.5 block truncate text-xs text-zinc-300">{albumTileMeta(album)}</small>
</button>
