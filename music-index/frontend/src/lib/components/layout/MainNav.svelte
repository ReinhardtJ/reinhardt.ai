<script lang="ts">
  import { LayoutGrid, Library, ListOrdered, Music } from "@lucide/svelte";
  import type { Page } from "../../domain/routing";
  import { useApp } from "../../state/app.svelte";

  const app = useApp();
  const links: { page: Page; label: string; icon: typeof Music }[] = [
    { page: "uebersicht", label: "Übersicht", icon: LayoutGrid },
    { page: "bibliothek", label: "Bibliothek", icon: Library },
    { page: "alben", label: "Alben", icon: Music },
    { page: "beschaffung", label: "Beschaffung", icon: ListOrdered },
  ];
</script>

<nav
  aria-label="Hauptnavigation"
  class="order-3 flex h-11 w-full items-center justify-between gap-2 overflow-x-auto whitespace-nowrap sm:justify-start sm:gap-6 sm:overflow-visible md:order-none md:h-full md:w-auto md:gap-4 lg:gap-5 xl:gap-8"
>
  {#each links as { page, label, icon: Icon } (page)}
    {@const current = app.page === page}
    <a
      href="#{page}"
      aria-current={current ? "page" : undefined}
      class={[
        "relative flex h-full items-center gap-2 text-xs font-medium sm:text-sm",
        current
          ? "text-lime-300 after:absolute after:inset-x-0 after:-bottom-px after:h-0.5 after:bg-lime-300"
          : "text-zinc-400 hover:text-white",
      ]}
    >
      <Icon class="hidden size-4.5 lg:block" />{label}
      {#if page === "beschaffung" && app.procurement.items.length}
        <span class="min-w-5 rounded-md bg-lime-300/10 px-1.5 text-center text-xs font-semibold text-lime-300"
          >{app.procurement.items.length}</span
        >
      {/if}
    </a>
  {/each}
</nav>
