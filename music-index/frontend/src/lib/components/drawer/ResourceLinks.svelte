<script lang="ts">
  import type { ResourceLink } from "../../api/types";
  import { linkLabel, linkTitle } from "../../domain/links";
  import ExternalLink from "../common/ExternalLink.svelte";

  let { links, prefix = "" }: { links: ResourceLink[]; prefix?: string } = $props();
</script>

{#each links.filter((l) => l.kind === "stream" && l.url) as link (link.id)}
  <ExternalLink label={linkLabel(link, prefix)} url={link.url} title={linkTitle(link)} />
{/each}
