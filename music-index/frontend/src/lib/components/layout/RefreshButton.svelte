<script lang="ts">
  import { RefreshCw } from "@lucide/svelte";
  import { useApp } from "../../state/app.svelte";
  import SquareButton from "../common/SquareButton.svelte";

  const app = useApp();
</script>

<SquareButton
  title="Index neu laden"
  aria-label="Index neu laden"
  disabled={app.library.refreshing || app.library.savingOriginal.size > 0}
  class="disabled:[&_svg]:motion-safe:animate-spin"
  onclick={() => app.refresh()}
>
  <RefreshCw />
</SquareButton>
