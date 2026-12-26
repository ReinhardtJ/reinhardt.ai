<!-- Failures and open issues of the sync. The overview shows it only if there are any. -->
<script lang="ts">
  import RefreshCwOff from "@lucide/svelte/icons/refresh-cw-off";
  import type { SyncIssue, SyncStatus } from "../../api/types";
  import type { Catalog } from "../../domain/catalog";
  import { formatDate, formatTimestamp, plural } from "../../domain/format";
  import { useApp } from "../../state/app.svelte";
  import LinkButton from "../common/LinkButton.svelte";
  import Panel from "./Panel.svelte";
  import PanelTitle from "./PanelTitle.svelte";

  let { catalog, status }: { catalog: Catalog; status: SyncStatus } = $props();
  const app = useApp();

  const EXPLANATIONS: Record<SyncIssue["kind"], string> = {
    unknown_file: "Datei noch nicht im Index. Die Playlist wird erst danach aktualisiert.",
    lost_on_server: "In Navidrome verloren gegangen und deshalb nicht mehr in der Playlist.",
  };
  const trackOf = (issue: SyncIssue) =>
    issue.track_id === null ? undefined : catalog.byId.get(issue.track_id);
</script>

<Panel class="col-span-full">
  <div class="flex flex-wrap items-center justify-between gap-2">
    <PanelTitle icon={RefreshCwOff}>Sync</PanelTitle>
    {#if status.issues.length}
      <span class="text-sm text-zinc-400">
        {plural(status.issues.length, "offener Fall", "offene Fälle")}
      </span>
    {/if}
  </div>
  {#if status.error || status.stale}
    <p class="mt-3 text-sm text-zinc-300">
      {status.error ? "Der letzte Sync war nicht vollständig." : "Der Sync läuft nicht."}
      {#if status.succeeded_at}
        Zuletzt erfolgreich: {formatTimestamp(Date.parse(status.succeeded_at) / 1000)}.
      {/if}
      {#if status.error}
        <span class="mt-1 block text-xs break-words text-zinc-400">{status.error}</span>
      {/if}
    </p>
  {/if}
  {#if status.issues.length}
    <ul class="mt-3 max-h-80 divide-y divide-zinc-800 overflow-y-auto">
      {#each status.issues as issue (issue.id)}
        {@const track = trackOf(issue)}
        <li class="flex items-center justify-between gap-4 py-2.5 text-sm">
          <div class="min-w-0">
            {#if track}
              <button type="button" class="block max-w-full truncate text-left font-medium hover:text-lime-300"
                onclick={() => app.openTrack(track)}>{issue.title}</button>
            {:else}
              <b class="block truncate font-medium">{issue.title}</b>
            {/if}
            <span class="block text-xs text-zinc-400">
              {issue.playlist} · seit {formatDate(issue.since)} · {EXPLANATIONS[issue.kind]}
            </span>
            {#if issue.path}
              <span class="block truncate text-xs text-zinc-400" title={issue.path}>{issue.path}</span>
            {/if}
          </div>
          {#if issue.kind === "lost_on_server"}
            <LinkButton class="shrink-0" onclick={() => app.sync.dismiss(issue.id)}>Erledigt</LinkButton>
          {/if}
        </li>
      {/each}
    </ul>
  {/if}
  {#if app.sync.dismissError}
    <p class="mt-2 text-sm text-zinc-300" role="alert">Nicht gespeichert. Bitte Index neu laden.</p>
  {/if}
</Panel>
