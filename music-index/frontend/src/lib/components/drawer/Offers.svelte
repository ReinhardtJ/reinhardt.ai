<script lang="ts">
  import ArrowUpRight from "@lucide/svelte/icons/arrow-up-right";
  import Disc3 from "@lucide/svelte/icons/disc-3";
  import Download from "@lucide/svelte/icons/download";
  import ShoppingBag from "@lucide/svelte/icons/shopping-bag";
  import type { Edition, OfferCheck, ResourceLink } from "../../api/types";
  import { offerRows, priceLabel, qualityLabel } from "../../domain/offers";
  import { safeHref } from "../../domain/links";
  import { useApp } from "../../state/app.svelte";
  import DetailHeading from "./DetailHeading.svelte";

  let { direct = [], editions, trackId }: {
    direct?: ResourceLink[];
    editions: Edition[];
    trackId?: number;
  } = $props();

  const app = useApp();
  const rows = $derived(offerRows(direct, editions, trackId));
  const history = $derived.by(() => {
    const checks = app.catalog?.offerChecks ?? {};
    const keys = trackId == null ? editions.map(e => "r" + e.id) : ["t" + trackId];
    return keys.flatMap(k => checks[k] ?? []);
  });
  const result: Record<OfferCheck["outcome"], string> = {
    found: "Gefunden", no_match: "Kein Treffer", review: "Prüfen",
    rejected: "Verworfen", error: "Abruf fehlgeschlagen",
  };
</script>

{#if rows.length || history.length}
  <section aria-label="Bezugsquellen">
    <DetailHeading>Bezugsquellen</DetailHeading>
    {#if !rows.length}
      <p class="text-sm text-zinc-400">Noch kein bestätigtes Angebot.</p>
    {/if}
    <div class="space-y-2">
      {#each rows as { link, edition } (link.id)}
        {@const physical = link.offer?.delivery === "physical"}
        {@const count = link.offer?.track_ids.length ?? 0}
        {@const formats = link.offer?.formats ?? []}
        <div class="rounded-xl border border-zinc-800 bg-zinc-900/60 text-sm">
          <a class="group block rounded-xl p-3 hover:bg-zinc-800/60 focus-visible:outline-lime-300"
            href={safeHref(link.url)} target="_blank" rel="noopener noreferrer">
            <div class="flex flex-wrap items-center justify-between gap-2">
              <span class="flex items-center gap-2 font-semibold">
                {#if physical}<Disc3 class="size-4" />
                {:else if link.kind === "free"}<Download class="size-4" />
                {:else}<ShoppingBag class="size-4" />{/if}
                {link.provider}
              </span>
              <span class="flex items-center gap-1 font-semibold text-lime-300 tabular-nums group-hover:underline">
                {priceLabel(link)} <ArrowUpRight class="size-4" />
              </span>
            </div>
            <p class="mt-1.5 break-words text-zinc-200">
              {edition ? "Album · " + edition.title : "Einzeltitel"}
              {#if edition && count} · {count} {count === 1 ? "geprüfter Titel" : "geprüfte Titel"}{/if}
            </p>
            <p class="mt-1 text-xs text-zinc-400">
              {physical ? "Tonträger" : "Download"} · {qualityLabel(link)}
              {#if link.country} · {link.country}{:else} · Region offen{/if}
            </p>
            {#if link.status !== "available"}
              <p class="mt-1 text-xs text-amber-300">Kandidat · Angebot prüfen</p>
            {/if}
          </a>
          <details class="px-3 pb-2.5 text-xs text-zinc-400">
            <summary class="cursor-pointer hover:text-zinc-200">Details · {link.checked_at.slice(0, 10)}</summary>
            {#if formats.length > 1}
              <p class="mt-2">{formats.map(f => f.format).join(" · ")}</p>
            {/if}
            {#if edition}
              <p class="mt-2">{[edition.release_date, edition.country, edition.total_tracks && edition.total_tracks + " Titel"].filter(Boolean).join(" · ")}</p>
            {/if}
            {#if link.offer?.notes}<p class="mt-2">{link.offer.notes}</p>{/if}
          </details>
        </div>
      {/each}
    </div>
    {#if history.length}
      <details class="mt-3 text-xs text-zinc-400">
        <summary class="cursor-pointer hover:text-zinc-200">Rechercheverlauf ({history.length})</summary>
        {#each history as check}
          <div class="mt-2 border-l border-zinc-700 pl-3">
            <b class="text-zinc-300">{check.provider} · {result[check.outcome]}</b>
            <p>{check.checked_at} · {check.reason}</p>
          </div>
        {/each}
      </details>
    {/if}
  </section>
{/if}
