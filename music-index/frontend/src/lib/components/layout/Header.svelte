<script lang="ts">
  import MainNav from "./MainNav.svelte";
  import RefreshButton from "./RefreshButton.svelte";
  import SearchBox from "./SearchBox.svelte";
</script>

<header class="sticky top-0 z-10 border-b border-zinc-800 bg-zinc-950/95 backdrop-blur-lg">
  <div
    class="page-width flex flex-wrap items-center pt-4 md:h-18 md:flex-nowrap md:gap-4 md:pt-0 lg:gap-6 xl:gap-16"
  >
    <a
      class="flex items-center gap-2 text-lg font-bold tracking-tight sm:text-xl lg:gap-2.5"
      href="#uebersicht"><img class="size-6 sm:size-8" alt="" src="/icon.svg" />Musikindex</a
    >
    <MainNav />
    <div class="ml-auto flex items-center gap-2 md:gap-3.5">
      <SearchBox />
      <RefreshButton />
    </div>
  </div>
</header>
