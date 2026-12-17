<!-- Label/value list. Empty values are marked; raw mode shows JSON. -->
<script lang="ts">
  import { display } from "../../domain/format";

  const RAW = "font-mono text-xs/relaxed whitespace-pre-wrap";
  let { data, raw = false }: { data: Record<string, unknown>; raw?: boolean } = $props();
</script>

<dl>
  {#each Object.entries(data) as [key, value] (key)}
    {@const shown = raw ? JSON.stringify(value, null, 2) : value}
    <div class="grid grid-cols-5 gap-3 border-b border-zinc-800 py-2 text-sm">
      <dt class={["col-span-2 text-zinc-400", raw && RAW]}>{key}</dt>
      <dd class={["col-span-3", raw ? RAW : !shown && "text-orange-300"]}>{display(shown)}</dd>
    </div>
  {/each}
</dl>
