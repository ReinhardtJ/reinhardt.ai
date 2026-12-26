<script lang="ts">
  import { Lock } from "@lucide/svelte";
  import { formatTimestamp } from "../../domain/format";
  import { useApp } from "../../state/app.svelte";

  const app = useApp();
  const synced = $derived(app.sync.status?.succeeded_at);
</script>

<footer
  class="mt-8 flex flex-wrap items-center justify-between gap-2 border-t border-zinc-800 pt-5 pb-8 text-xs text-zinc-400"
>
  <span class="flex items-center gap-1.5"><Lock class="size-4" />Musikdateien schreibgeschützt</span>
  {#if synced}
    <span>Letzter Sync · {formatTimestamp(Date.parse(synced) / 1000)}</span>
  {:else if app.catalog}
    <span>Indexstand · {formatTimestamp(app.catalog.modified)}</span>
  {/if}
</footer>
