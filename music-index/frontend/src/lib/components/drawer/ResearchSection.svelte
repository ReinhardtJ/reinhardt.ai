<!-- Album hints, research outcome with MusicBrainz links, and the releases of a track. -->
<script lang="ts">
  import type { Track } from "../../api/types";
  import { albumSubtitle, editionCaption, editionsWithTrack } from "../../domain/albums";
  import { albumCover } from "../../domain/covers";
  import { formatDuration } from "../../domain/format";
  import { musicBrainz } from "../../domain/links";
  import { RESEARCH_STATES } from "../../domain/vocabulary";
  import { useApp } from "../../state/app.svelte";
  import Art from "../common/Art.svelte";
  import ExternalLink from "../common/ExternalLink.svelte";
  import DetailHeading from "./DetailHeading.svelte";
  import DetailText from "./DetailText.svelte";
  import Disclosure from "./Disclosure.svelte";
  import EditionEntry from "./EditionEntry.svelte";
  import ResourceLinks from "./ResourceLinks.svelte";
  import Offers from "./Offers.svelte";

  let { track }: { track: Track } = $props();
  const app = useApp();

  const hints = $derived(app.catalog?.hints.get(track.id));
  const research = $derived(app.catalog?.research.get(track.id));
  const direct = $derived(research?.links ?? app.catalog?.unassignedLinks.get(track.id) ?? []);
  const albums = $derived(app.catalog?.albumsByTrack.get(track.id) ?? []);
  const editions = $derived(editionsWithTrack(albums, track.id));
</script>

{#if hints}
  <Disclosure summary="Albumangaben aus den Quellen">
    {#each hints as name, i (i)}
      <DetailText>{name}</DetailText>
    {/each}
  </Disclosure>
{/if}
{#if research}
  <DetailHeading value={RESEARCH_STATES[research.outcome]}>Recherche</DetailHeading>
  <DetailText>{research.cohort} · {research.reason}</DetailText>
  {#if research.recording_mbid}
    <ExternalLink
      label={research.artist_credit + " – " + research.canonical_title}
      url={musicBrainz.recording(research.recording_mbid)}
    />
  {:else}
    {#each research.candidates as c, i (i)}
      <ExternalLink
        label={c.artist + " – " + c.title + " · " + formatDuration(c.seconds)}
        url={musicBrainz.recording(c.mbid)}
      />
    {/each}
  {/if}
{/if}
<ResourceLinks links={direct} />
<Offers {direct} editions={editions.map(e => e.edition)} trackId={track.id} />
{#if albums.length}
  <DetailHeading>Album ({albums.length})</DetailHeading>
  {#each albums as album (album.id)}
    <EditionEntry title={album.title} caption={albumSubtitle(album)} onclick={() => app.openAlbum(album)}>
      {#snippet lead()}<Art variant="entry" album src={albumCover(album)} />{/snippet}
    </EditionEntry>
  {/each}
  {#if editions.length}
    <DetailHeading>Ausgaben ({editions.length})</DetailHeading>
    {#each editions as { album, edition } (edition.id)}
      <EditionEntry title={edition.title} caption={editionCaption(edition)} onclick={() => app.openAlbum(album)}>
        {#snippet lead()}<Art variant="entry" album src={albumCover(album)} />{/snippet}
      </EditionEntry>
      <ResourceLinks links={edition.links} />
    {/each}
  {/if}
{/if}
