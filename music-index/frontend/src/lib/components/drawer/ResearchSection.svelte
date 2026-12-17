<!-- Album hints, research outcome with MusicBrainz links, and the releases of a track. -->
<script lang="ts">
  import type { Track } from "../../api/types";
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

  let { track }: { track: Track } = $props();
  const app = useApp();

  const hints = $derived(app.catalog?.hints.get(track.id));
  const research = $derived(app.catalog?.research.get(track.id));
  const albums = $derived(app.catalog?.albumsByTrack.get(track.id) ?? []);
</script>

{#if hints}
  <Disclosure summary="Albumangaben aus den Quellen">
    {#each hints as name, i (i)}
      <DetailText>{name}</DetailText>
    {/each}
  </Disclosure>
{/if}
{#if research}
  <DetailHeading>Recherche · {RESEARCH_STATES[research.outcome]}</DetailHeading>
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
  <ResourceLinks links={research.links} />
  {#if albums.length}
    <DetailHeading>Veröffentlichungen</DetailHeading>
  {/if}
  {#each albums as album (album.id)}
    <EditionEntry title={album.title} onclick={() => app.openAlbum(album)}>
      {#snippet lead()}<Art variant="entry" album src={albumCover(album)} />{/snippet}
    </EditionEntry>
    {#each album.editions.filter((e) => e.tracks.some((r) => r.track_id === track.id)) as edition (edition.id)}
      <ResourceLinks links={edition.links} prefix="Album · " />
    {/each}
  {/each}
{/if}
