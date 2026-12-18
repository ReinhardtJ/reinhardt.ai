<script lang="ts">
  import ShoppingBag from "@lucide/svelte/icons/shopping-bag";
  import ArrowRight from "@lucide/svelte/icons/arrow-right";
  import { exchangeRates } from "../../api/client";
  import { summarize } from "../../domain/acquisition";
  import { estimate, euroLabel, type ExchangeRates } from "../../domain/budget";
  import type { Catalog } from "../../domain/catalog";
  import { formatNumber, plural } from "../../domain/format";
  import { useApp } from "../../state/app.svelte";
  import Meter from "../common/Meter.svelte";
  import Panel from "./Panel.svelte";
  import PanelTitle from "./PanelTitle.svelte";

  let { catalog }: { catalog: Catalog } = $props();
  const app = useApp();
  const summary = $derived(summarize(catalog));
  const quota = $derived(summary.total ? formatNumber(100 * summary.available / summary.total, 1) + " %" : "–");
  const needsRates = $derived(summary.targets.some(t => t.links.some(l =>
    l.offer?.price_minor && l.offer.currency && l.offer.currency !== "EUR")));
  let rates = $state.raw<ExchangeRates | null>(null);
  let loading = $state(false);
  let preferLossless = $state(true);
  const qualityBudget = $derived(estimate(summary.targets, rates, true));
  const budget = $derived.by(() => {
    if (preferLossless) return qualityBudget;
    const cheap = estimate(summary.targets, rates, false);
    return cheap.total < qualityBudget.total ? cheap : qualityBudget;
  });
  const partial = $derived(budget.unknown || budget.missingRate || (needsRates && !rates));
  const rows = $derived([
    { filter: "free", label: "Kostenlos", count: summary.free },
    { filter: "lossless", label: "Verlustfrei", count: summary.lossless },
    { filter: "de", label: "Für DE bestätigt", count: summary.de },
    { filter: "open", label: "Geprüft, noch offen", count: summary.checked - summary.available },
  ]);
  const showTracks = (supply: string) => app.go("bibliothek", { kind: "song", supply });

  $effect(() => {
    loading = needsRates;
    if (!needsRates) return;
    let active = true;
    exchangeRates().catch(() => null).then(value => {
      if (active) {
        rates = value;
        loading = false;
      }
    });
    return () => { active = false; };
  });
</script>

<Panel class="col-span-full">
  <div class="flex flex-wrap items-center justify-between gap-2">
    <PanelTitle icon={ShoppingBag}>Beschaffung</PanelTitle>
    <button type="button" class="flex items-center gap-1.5 text-sm font-medium text-lime-300 hover:text-lime-200"
      onclick={() => app.go("alben", { supply: "available" })}>
      {plural(summary.albums, "Album", "Alben")} mit Angebot <ArrowRight class="size-4" />
    </button>
  </div>
  <div class="mt-4 grid gap-5 md:grid-cols-3 md:items-center md:gap-0">
    <div class="md:pr-6 lg:pr-9">
      <button type="button" class="group w-full text-left" onclick={() => showTracks("available")}>
        <span class="flex flex-wrap items-baseline gap-x-2">
          <b class="text-3xl tracking-tighter text-lime-300">{quota}</b>
          <span class="text-sm text-zinc-300 group-hover:text-lime-300">beschaffbar</span>
        </span>
        <Meter class="my-3" value={summary.available} total={summary.total} />
        <span class="text-sm text-zinc-300 group-hover:text-lime-300">
          {formatNumber(summary.available)} von {formatNumber(summary.total)} Einzeltiteln
        </span>
      </button>
      <button type="button" class="mt-1 block text-xs text-zinc-400 hover:text-lime-300"
        onclick={() => showTracks("checked")}>
        {formatNumber(summary.checked)} auf Angebote geprüft →
      </button>
    </div>
    <div class="border-y border-zinc-800 py-3 md:border-x md:border-y-0 md:px-6 md:py-0 lg:px-9">
      {#each rows as row (row.filter)}
        <button type="button" class="flex min-h-8 w-full items-center justify-between gap-2 text-sm text-zinc-300 hover:text-lime-300"
          onclick={() => showTracks(row.filter)}>
          {row.label}<b class="font-semibold">{formatNumber(row.count)}</b>
        </button>
      {/each}
    </div>
    <div class="md:pl-6 lg:pl-9">
      <h3 class="text-sm font-medium text-zinc-300">
        {!loading && partial ? "Geschätzte Teilsumme" : "Geschätzte Gesamtkosten"}
      </h3>
      <div class="mt-1 text-3xl font-semibold tracking-tighter text-white" aria-live="polite">
        {#if loading}…{:else if !budget.covered}–{:else}{euroLabel(budget.total)}{/if}
      </div>
      <p class="mt-1 text-xs text-zinc-400">
        {#if loading}
          Wechselkurse werden geladen …
        {:else}
          Für {formatNumber(budget.covered)} Titel
          {#if budget.unknown} · {plural(budget.unknown, "Preis offen", "Preise offen")}{/if}
          {#if budget.missingRate} · {budget.missingRate} ohne Kurs
          {:else if needsRates && !rates} · Nur Euro und Gratisangebote{/if}
        {/if}
      </p>
      <div class="mt-3 inline-flex flex-wrap gap-0.5 rounded-lg bg-zinc-950/70 p-1" role="group" aria-label="Preisberechnung">
        {#each [true, false] as quality}
          <button type="button" aria-pressed={quality === preferLossless}
            class="rounded-md px-2.5 py-1.5 text-xs font-medium text-zinc-400 hover:text-white aria-pressed:bg-zinc-800 aria-pressed:text-lime-300"
            onclick={() => preferLossless = quality}>
            {quality ? "Verlustfrei bevorzugt" : "Günstig"}
          </button>
        {/each}
      </div>
    </div>
  </div>
  <details class="mt-4 border-t border-zinc-800 pt-3 text-xs leading-5 text-zinc-400">
    <summary class="w-fit hover:text-lime-300">Wie wird gerechnet?</summary>
    <div class="mt-2 grid gap-3 md:grid-cols-2 md:gap-8">
      <p>
        Die Quote bezieht sich auf alle Einzeltitel. Es zählen bestätigte Einzelangebote und geprüfte
        Titel auf einer angebotenen Ausgabe, auch bei offener Region. Streaming zählt nicht.
        Ein Titel kann kostenlos und verlustfrei erhältlich sein.
      </p>
      <div>
        <p class="font-medium text-zinc-200">
          {plural(budget.singles, "Einzeltitel", "Einzeltitel")} · {plural(budget.albums, "Album", "Alben")}
          {#if budget.subtotals.length} · {budget.subtotals.join(" + ")}{/if}
        </p>
        <p>
          Die Schätzung kombiniert Einzelkäufe, Alben und Gratisdownloads. Sie zählt jedes Album einmal
          und lässt bereits vorhandene Originale aus. Angebote mit freier Preiswahl ohne bekannten Mindestpreis bleiben offen.
          {budget.minimum ? "Mindestpreise sind enthalten. " : ""}Gebühren und Versand können hinzukommen.
          Es kann günstigere Kombinationen geben.
        </p>
        {#if needsRates && !loading}
          <p class="mt-1">
            {#if rates}
              EZB-Referenzkurse vom {rates.date.split("-").reverse().join(".")}
            {:else}
              Wechselkurse fehlen. Die Summe enthält nur Europreise und kostenlose Angebote.
            {/if}
          </p>
        {/if}
      </div>
    </div>
  </details>
</Panel>
