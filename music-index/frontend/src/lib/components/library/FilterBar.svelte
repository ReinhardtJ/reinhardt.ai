<script lang="ts">
  import type { FilterControl } from "../../domain/library";
  import LinkButton from "../common/LinkButton.svelte";
  import Select from "../common/Select.svelte";

  let {
    controls,
    active,
    onchange,
    onreset,
  }: {
    controls: FilterControl[];
    active: boolean;
    onchange: (key: string, value: string) => void;
    onreset: () => void;
  } = $props();
</script>

<div class="my-4 grid grid-cols-2 gap-2 sm:my-6 sm:flex sm:flex-wrap sm:gap-2.5">
  {#each controls as control, i (control.key)}
    <Select
      label={control.title}
      options={control.options}
      value={control.value}
      highlight={!!control.value}
      class={i === controls.length - 1 ? "md:ml-auto" : ""}
      onchange={(value) => onchange(control.key, value)}
    />
  {/each}
  {#if active}
    <LinkButton class="px-2 py-1" onclick={onreset}>Zurücksetzen</LinkButton>
  {/if}
</div>
