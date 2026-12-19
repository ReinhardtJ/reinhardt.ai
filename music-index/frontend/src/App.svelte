<script lang="ts">
  import { setLucideProps } from "@lucide/svelte";
  import AlbumsPage from "./lib/components/albums/AlbumsPage.svelte";
  import Drawer from "./lib/components/drawer/Drawer.svelte";
  import Footer from "./lib/components/layout/Footer.svelte";
  import Header from "./lib/components/layout/Header.svelte";
  import Player from "./lib/components/layout/Player.svelte";
  import LibraryPage from "./lib/components/library/LibraryPage.svelte";
  import Overview from "./lib/components/overview/Overview.svelte";
  import ProcurementPage from "./lib/components/procurement/ProcurementPage.svelte";
  import { useApp } from "./lib/state/app.svelte";

  const app = useApp();
  setLucideProps({ size: 18, strokeWidth: 1.8 });

  $effect(() => {
    app.refresh();
  });
</script>

<svelte:window onhashchange={() => app.route()} />

<Header />
<main class="page-width pt-4 sm:pt-8">
  {#if app.library.status}
    <div class="py-20 text-center text-zinc-400" role="status">{app.library.status}</div>
  {/if}
  {#if app.catalog && app.page}
    {#if app.page === "uebersicht"}
      <Overview catalog={app.catalog} />
    {:else if app.page === "alben"}
      <AlbumsPage catalog={app.catalog} />
    {:else if app.page === "beschaffung"}
      <ProcurementPage catalog={app.catalog} />
    {:else}
      <LibraryPage catalog={app.catalog} />
    {/if}
  {/if}
  <Footer />
</main>
<Player />
<Drawer />
