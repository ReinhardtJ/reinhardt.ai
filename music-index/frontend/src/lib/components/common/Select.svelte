<!-- A select whose empty choice doubles as its label. -->
<script lang="ts">
  import type { ClassValue } from "svelte/elements";

  let {
    label,
    options,
    value,
    onchange,
    highlight = false,
    class: className = "",
  }: {
    label: string;
    options: [value: string, label: string][];
    value: string;
    onchange: (value: string) => void;
    highlight?: boolean;
    class?: ClassValue;
  } = $props();
</script>

<select
  aria-label={label}
  class={[
    "h-9 w-full min-w-0 rounded-lg border bg-zinc-900 px-2.5 text-xs hover:bg-zinc-800 sm:w-auto sm:max-w-full sm:text-sm",
    highlight ? "border-lime-300/60 text-lime-300" : "border-zinc-700 text-zinc-300",
    className,
  ]}
  {value}
  onchange={(e) => onchange(e.currentTarget.value)}
>
  <option value="">{label}</option>
  {#each options as [key, name] (key)}
    <option value={key}>{name}</option>
  {/each}
</select>
