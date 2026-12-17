<!-- One tag on the coverage panel or in the coverage drawer; a click lists the gaps. -->
<script lang="ts">
  import type { Track } from "../../api/types";
  import { formatPercent } from "../../domain/format";
  import type { Gap } from "../../domain/vocabulary";
  import { useApp } from "../../state/app.svelte";
  import Meter from "../common/Meter.svelte";

  let { gap, local, detailed = false }: { gap: Gap; local: Track[]; detailed?: boolean } = $props();
  const app = useApp();

  const gaps = $derived(local.filter(gap.isMissing).length);
  const present = $derived(local.length - gaps);
  const label = $derived(
    gap.name + " · " + present + " von " + local.length + " vorhanden. Fehlende anzeigen",
  );
</script>

<button
  type="button"
  title={label}
  aria-label={label}
  class={[
    "group flex min-h-8 w-full items-center gap-2 text-left text-sm text-zinc-300 hover:text-lime-300",
    detailed && "my-2.5",
  ]}
  onclick={() => app.go("bibliothek", { tag: gap.key })}
>
  <span class={["shrink-0", detailed ? "w-28 sm:w-32" : "w-28 lg:w-24 xl:w-28"]}>{gap.name}</span>
  <Meter class="min-w-0 flex-1 group-hover:brightness-110" value={present} total={local.length} />
  <b
    class={[
      "shrink-0 text-right font-medium",
      detailed ? "w-24 text-lime-300" : "w-12 text-zinc-200",
    ]}
    >{detailed ? gaps + (gaps === 1 ? " fehlt" : " fehlen") : formatPercent(present, local.length)}</b
  >
</button>
