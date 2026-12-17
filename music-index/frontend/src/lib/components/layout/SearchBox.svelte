<script lang="ts">
  import { Search } from "@lucide/svelte";
  import { useApp } from "../../state/app.svelte";

  const app = useApp();
  let input: HTMLInputElement;

  function focusOnSlash(event: KeyboardEvent) {
    if (event.key === "/" && !app.drawer.open && document.activeElement !== input) {
      event.preventDefault();
      input.focus();
    }
  }
</script>

<svelte:document onkeydown={focusOnSlash} />

<label
  class="flex h-9 w-36 items-center gap-1.5 rounded-lg border border-zinc-700 bg-zinc-900 px-2 text-sm text-zinc-400 focus-within:border-lime-300 sm:w-48 sm:gap-2 sm:px-3 lg:w-56 xl:w-72"
>
  <Search class="size-4 shrink-0" />
  <input
    bind:this={input}
    type="search"
    aria-label="Musik suchen"
    placeholder="Suchen …"
    autocomplete="off"
    class="w-full min-w-0 bg-transparent text-white outline-none placeholder:text-zinc-500"
    value={app.search}
    oninput={(e) => app.setSearch(e.currentTarget.value)}
  />
  {#if !app.search}
    <kbd
      class="hidden min-w-5 rounded border border-zinc-700 text-center font-mono text-xs md:block"
      >/</kbd
    >
  {/if}
</label>
