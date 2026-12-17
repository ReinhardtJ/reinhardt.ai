<script lang="ts">
  import type { Snippet } from "svelte";
  import type { HTMLButtonAttributes } from "svelte/elements";

  let { children, class: className = "", ...rest }: HTMLButtonAttributes & { children: Snippet } =
    $props();
</script>

<button
  type="button"
  class={[
    "flex size-9 items-center justify-center rounded-lg border border-zinc-700 bg-zinc-900 text-zinc-300 hover:bg-zinc-800 hover:text-white",
    className,
  ]}
  {...rest}
>
  {@render children()}
</button>
