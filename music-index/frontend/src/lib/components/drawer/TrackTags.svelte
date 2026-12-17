<!-- Paths and raw embedded tags, loaded when the drawer opens. -->
<script lang="ts">
  import type { Track } from "../../api/types";
  import { useApp } from "../../state/app.svelte";
  import DetailHeading from "./DetailHeading.svelte";
  import DetailText from "./DetailText.svelte";
  import Disclosure from "./Disclosure.svelte";
  import Fields from "./Fields.svelte";

  let { track }: { track: Track } = $props();
  const app = useApp();
  const detail = $derived(app.library.trackDetail(track));
</script>

<div>
  {#await detail}
    Tags werden geladen …
  {:then info}
    {#if info.paths.length > 1}
      <DetailHeading>Alle Pfade</DetailHeading>
      {#each info.paths as path (path)}
        <DetailText>{path}</DetailText>
      {/each}
    {/if}
    <Disclosure summary={"Alle eingebetteten Tags (" + Object.keys(info.tags).length + ")"}>
      <Fields data={info.tags} raw />
    </Disclosure>
  {:catch}
    Tags nicht verfügbar. Bitte den Index neu laden.
  {/await}
</div>
