<!-- Quiet text button. "shelf" is the larger variant, "accent" stays green. -->
<script lang="ts">
  import type { Snippet } from "svelte";
  import type { ClassValue } from "svelte/elements";

  let {
    onclick,
    variant = "default",
    class: className = "",
    children,
  }: {
    onclick: () => void;
    variant?: "default" | "shelf" | "accent";
    class?: ClassValue;
    children: Snippet;
  } = $props();

  const variants = {
    default: "gap-1 text-sm text-zinc-400 hover:text-white",
    shelf: "gap-2 text-xs text-zinc-400 hover:text-white sm:text-sm",
    accent: "gap-1 text-sm text-lime-300",
  };
</script>

<button
  type="button"
  class={["flex items-center font-medium [&_svg]:size-4", variants[variant], className]}
  {onclick}
>
  {@render children()}
</button>
