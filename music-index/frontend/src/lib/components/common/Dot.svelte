<script lang="ts">
  import type { ChartColor } from "../../domain/quality";
  import { DOT_CLASSES } from "./colors";

  let { color }: { color: ChartColor } = $props();
</script>

<span class={["size-2 shrink-0 rounded-full", DOT_CLASSES[color]]}></span>
