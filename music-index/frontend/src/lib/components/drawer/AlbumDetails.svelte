<script lang="ts">
  import { albumSubtitle, editionCaption } from "../../domain/albums";
  import type { AlbumView } from "../../domain/catalog";
  import { albumCover } from "../../domain/covers";
  import { musicBrainz } from "../../domain/links";
  import { useApp } from "../../state/app.svelte";
  import ExternalLink from "../common/ExternalLink.svelte";
  import DetailHeading from "./DetailHeading.svelte";
  import DetailText from "./DetailText.svelte";
  import EditionEntry from "./EditionEntry.svelte";
  import Fields from "./Fields.svelte";
  import Intro from "./Intro.svelte";
  import ResourceLinks from "./ResourceLinks.svelte";
  import Offers from "./Offers.svelte";
  import ProcurementToggle from "./ProcurementToggle.svelte";

  let { album }: { album: AlbumView } = $props();
  const app = useApp();

  const counts = $derived({
    "Im Index": String(album.members.length),
    Lokal: String(album.members.filter((t) => t.present).length),
    "Original bestätigt": String(album.members.filter((t) => t.original === "yes").length),
  });
</script>

<Intro src={albumCover(album)} album title={album.title} lines={[album.artist, albumSubtitle(album)]} />
<ProcurementToggle target={{ album_id: album.id }} />
<Fields data={counts} />
<Offers editions={album.editions} />
{#if album.group_mbid}
  <ExternalLink label="MusicBrainz" url={musicBrainz.releaseGroup(album.group_mbid)} />
{/if}
{#each album.editions as edition (edition.id)}
  <DetailHeading>{edition.title}</DetailHeading>
  <DetailText>{editionCaption(edition)}</DetailText>
  {#each edition.tracks as entry (entry.disc + "." + entry.position + ":" + entry.track_id)}
    {@const track = app.catalog?.byId.get(entry.track_id)}
    {#if track}
      <EditionEntry title={track.display_title} onclick={() => app.openTrack(track)}>
        {#snippet lead()}<span class="text-zinc-400">{entry.disc}.{entry.number || entry.position}</span>{/snippet}
      </EditionEntry>
    {/if}
  {/each}
  <ResourceLinks links={edition.links} />
  {#if edition.release_mbid}
    <ExternalLink label="Ausgabe auf MusicBrainz" url={musicBrainz.release(edition.release_mbid)} />
  {/if}
{/each}
