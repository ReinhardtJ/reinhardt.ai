<!-- Filter and sort selects in an even grid; sorting takes the last cell. -->
<script lang="ts">
  import type { FilterControl } from "../../domain/library";
  import Select from "../common/Select.svelte";

  let {
    controls,
    onchange,
  }: {
    controls: FilterControl[];
    onchange: (key: string, value: string) => void;
  } = $props();
</script>

<div class="my-4 grid grid-cols-2 gap-2 sm:my-6 sm:grid-cols-3 sm:gap-2.5 lg:grid-cols-4 xl:grid-cols-6">
  {#each controls as control (control.key)}
    <Select
      label={control.title}
      options={control.options}
      value={control.value}
      highlight={!!control.value}
      onchange={(value) => onchange(control.key, value)}
    />
  {/each}
</div>
