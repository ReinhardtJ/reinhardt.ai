<script lang="ts">
  import { TRACK_COLUMNS as col, TRACK_ROW } from "./grid";
</script>

<div class={[TRACK_ROW, "border-t text-xs text-zinc-400"]}>
  <span class={col.title}>Titel und Interpret</span>
  <span class={col.album}>Album</span>
  <span class={col.audio}>Audio</span>
  <span class={col.duration}>Dauer</span>
  <span class={col.file}>Datei</span>
  <span class={col.origin}>Original</span>
  <span class={col.chevron}></span>
</div>
