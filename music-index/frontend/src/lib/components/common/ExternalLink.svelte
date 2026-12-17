<!-- Outbound reference. Only https URLs become links; others stay as plain text. -->
<script lang="ts">
  import { safeHref } from "../../domain/links";

  let { label, url, title }: { label: string; url: string | null | undefined; title?: string } =
    $props();
  const href = $derived(safeHref(url));
</script>

<a
  class="my-3 block w-fit text-sm text-lime-300 hover:underline"
  {href}
  target={href && "_blank"}
  rel={href && "noopener noreferrer"}
  {title}>{label} ↗</a
>
