<!-- "Aus der Sammlung": seven covers, fewer on narrow screens. -->
<script lang="ts">
  import { Shuffle } from "@lucide/svelte";
  import { useApp } from "../../state/app.svelte";
  import LinkButton from "../common/LinkButton.svelte";
  import TrackTile from "./TrackTile.svelte";

  const app = useApp();
  const SHELF_SIZE = 7;

  /** One full row per breakpoint: 6 tiles in 3 columns on phones, then 4, 5, 6 and 7. */
  const VISIBILITY = ["", "", "", "", "sm:hidden md:block", "sm:hidden lg:block", "hidden xl:block"];
</script>

<section class="mt-8">
  <div class="flex items-center justify-between">
    <h2 class="text-xl font-semibold tracking-tight sm:text-2xl">Aus der Sammlung</h2>
    <LinkButton variant="shelf" onclick={() => app.library.shuffleShelf()}
      ><Shuffle />Neu mischen</LinkButton
    >
  </div>
  <div
    class="mt-4 grid grid-cols-3 gap-4 sm:grid-cols-4 md:grid-cols-5 lg:grid-cols-6 xl:grid-cols-7 xl:gap-6"
  >
    {#each app.library.shelf.slice(0, SHELF_SIZE) as track, i (track.id)}
      <TrackTile {track} class={VISIBILITY[i]} />
    {/each}
  </div>
</section>
