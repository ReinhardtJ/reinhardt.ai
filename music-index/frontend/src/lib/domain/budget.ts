import type { ResourceLink } from "../api/types";
import { lossless } from "./acquisition";

export interface ExchangeRates {
  date: string;
  rates: Record<string, number>;
}

export type Target = { id: number; links: ResourceLink[] };
type Product = { link: ResourceLink; euros: number; tracks: Set<number> };

const currencyFormats = new Map<string, Intl.NumberFormat>();
function currencyFormat(currency: string) {
  let format = currencyFormats.get(currency);
  if (!format) {
    format = new Intl.NumberFormat("de-DE", { style: "currency", currency });
    currencyFormats.set(currency, format);
  }
  return format;
}

function majorUnits(amount: number, currency: string) {
  const decimals = currencyFormat(currency).resolvedOptions().maximumFractionDigits ?? 2;
  return amount / 10 ** decimals;
}

export const euroLabel = (euros: number) => currencyFormat("EUR").format(euros);

function inEuros(link: ResourceLink, fx: ExchangeRates | null) {
  if (link.kind === "free") return 0;
  const d = link.offer;
  if (!d?.currency || d.price_minor == null) return null;
  const rate = d.currency === "EUR" ? 1 : fx?.rates[d.currency];
  return rate ? majorUnits(d.price_minor, d.currency) / rate : null;
}

/** Build a feasible estimate. Count each purchase once, even across overlapping editions. */
export function estimate(targets: Target[], fx: ExchangeRates | null, preferLossless: boolean) {
  const products = new Map<number, Product>();
  const pending = new Set<number>();
  const forced = new Set<Product>();
  let unknown = 0, missingRate = 0;
  for (const { id, links } of targets) {
    const priced = links.flatMap(link => {
      const euros = inEuros(link, fx);
      return euros == null ? [] : [{ link, euros }];
    });
    if (!priced.length) {
      if (links.some(l => l.offer?.price_minor != null && l.offer.currency)) missingRate++;
      else unknown++;
      continue;
    }
    const losslessOnly = preferLossless && priced.some(p => lossless(p.link));
    const choices = priced.filter(p => !losslessOnly || lossless(p.link));
    pending.add(id);
    for (const { link, euros } of choices) {
      const product = products.get(link.id) ?? { link, euros, tracks: new Set<number>() };
      product.tracks.add(id);
      products.set(link.id, product);
      if (choices.length === 1 || euros === 0) forced.add(product);
    }
  }

  const covered = pending.size;
  const basket: Product[] = [];
  function take(product: Product) {
    basket.push(product);
    for (const id of product.tracks) pending.delete(id);
  }
  for (const product of [...forced].sort((a, b) => a.euros - b.euros)) {
    if ([...product.tracks].some(id => pending.has(id))) take(product);
  }

  // Greedy set cover on the remaining tracks. Prefer a bundle on a tie.
  while (pending.size) {
    let best: Product | undefined;
    let cost = Infinity, size = 0;
    for (const p of products.values()) {
      let count = 0;
      for (const id of p.tracks) if (pending.has(id)) count++;
      if (!count) continue;
      const unit = p.euros / count;
      if (unit < cost || (unit === cost && count > size)) {
        best = p;
        cost = unit;
        size = count;
      }
    }
    take(best!);
  }

  // Later bundles can supersede an earlier purchase.
  const uses = new Map<number, number>();
  for (const p of basket) for (const id of p.tracks) uses.set(id, (uses.get(id) ?? 0) + 1);
  const items = basket.sort((a, b) => b.euros - a.euros).filter(p => {
    if ([...p.tracks].some(id => uses.get(id) === 1)) return true;
    for (const id of p.tracks) uses.set(id, uses.get(id)! - 1);
    return false;
  });
  const sums = new Map<string, number>();
  for (const { link } of items) {
    const d = link.offer;
    if (d?.currency && d.price_minor) {
      sums.set(d.currency, (sums.get(d.currency) ?? 0) + d.price_minor);
    }
  }
  const subtotals = [...sums].map(([currency, value]) =>
    currencyFormat(currency).format(majorUnits(value, currency)));
  return {
    covered, unknown, missingRate, subtotals,
    total: items.reduce((sum, p) => sum + p.euros, 0),
    albums: items.filter(p => p.link.release_id != null).length,
    singles: items.filter(p => p.link.track_id != null).length,
    minimum: items.some(p => p.link.offer?.price_type === "minimum"),
  };
}
