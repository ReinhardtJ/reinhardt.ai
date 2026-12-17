<script lang="ts">
  import type { PlaylistMembership } from "../../api/types";
  import { safeHref } from "../../domain/links";
  import DetailHeading from "./DetailHeading.svelte";
  import DetailText from "./DetailText.svelte";

  let { playlists }: { playlists: PlaylistMembership[] } = $props();
</script>

<DetailHeading>Playlists</DetailHeading>
{#each playlists as p (p.id + ":" + p.position)}
  {@const href = safeHref(p.url)}
  <DetailText
    ><a {href} target={href && "_blank"} rel={href && "noopener noreferrer"}
      >{p.platform} · {p.name} · Nr. {p.position}{p.url ? " ↗" : " · Ohne Titellink"}</a
    ></DetailText
  >
{/each}
