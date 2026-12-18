import type { Edition, ResourceLink } from "../api/types";
import { formatNumber } from "./format";
import { safeHref } from "./links";

export interface OfferRow {
  link: ResourceLink;
  edition?: Edition;
}

export function priceLabel(link: ResourceLink) {
  const d = link.offer;
  if (link.kind === "free") return "Kostenlos";
  if (d?.price_minor != null && d.currency) {
    const formatter = new Intl.NumberFormat("de-DE", {
      style: "currency", currency: d.currency, currencyDisplay: "code",
    });
    const digits = formatter.resolvedOptions().maximumFractionDigits ?? 2;
    return (d.price_type === "minimum" ? "ab " : "") + formatter.format(d.price_minor / 10 ** digits);
  }
  return link.kind === "name_your_price" ? "Freie Preiswahl" : "Preis im Shop";
}

export function qualityLabel(link: ResourceLink) {
  const formats = link.offer?.formats ?? [];
  const best = formats.find((f) => f.lossless && f.format === "FLAC")
    ?? formats.find((f) => f.lossless) ?? formats[0];
  if (!best) return "Format offen";
  return [
    best.format, best.bit_depth && best.bit_depth + " Bit",
    best.sample_rate_hz && formatNumber(best.sample_rate_hz / 1000, 3) + " kHz",
  ].filter(Boolean).join(" · ");
}

function rank({ link }: OfferRow) {
  const formats = link.offer?.formats ?? [];
  const quality = formats.some((f) => f.lossless) ? 0 : formats[0]?.lossless === 0 ? 2 : 1;
  return (link.status === "available" ? 0 : 20) +
    (link.offer?.delivery === "physical" ? 10 : 0) +
    (link.kind === "free" ? 0 : 3) + quality;
}

/** Never infer purchase availability from an album group or from a streaming URL. */
export function offerRows(direct: ResourceLink[], editions: Edition[], trackId?: number) {
  const rows: OfferRow[] = direct.map((link) => ({ link }));
  for (const edition of editions) {
    for (const link of edition.links) {
      if (trackId != null && (!edition.tracks.some((t) => t.track_id === trackId)
        || (link.offer && !link.offer.track_ids.includes(trackId)))) continue;
      rows.push({ link, edition });
    }
  }
  return rows.filter(({ link }) => link.kind !== "stream" && safeHref(link.url)
    && (link.status === "available" || link.status === "uncertain"))
    .sort((a, b) => rank(a) - rank(b));
}
