/** Pure German display formatting. */

export const formatNumber = (n: number, decimals = 0) =>
  n.toLocaleString("de-DE", { maximumFractionDigits: decimals });

export const formatSize = (bytes: number) =>
  bytes >= 1e9 ? formatNumber(bytes / 1e9, 2) + " GB" : formatNumber(bytes / 1e6, 1) + " MB";

export const formatPercent = (n: number, total: number) =>
  total ? Math.round((n * 100) / total) + " %" : "–";

/** Kilobits per second, 0 when unknown. */
export const kbps = (bitrateBps: number | null | undefined) => Math.round((bitrateBps ?? 0) / 1000);

/** Track lengths as m:ss, an en dash when unknown or zero. */
export function formatDuration(seconds: number | null | undefined) {
  const n = Math.round(seconds ?? 0);
  return n ? Math.floor(n / 60) + ":" + String(n % 60).padStart(2, "0") : "–";
}

/** Total listening time, for example "12 Std. 5 Min.". */
export function formatTotalDuration(seconds: number) {
  const minutes = Math.round(seconds / 60);
  return Math.floor(minutes / 60) + " Std. " + (minutes % 60) + " Min.";
}

export const formatTimestamp = (unixSeconds: number) =>
  new Date(unixSeconds * 1000).toLocaleString("de-DE", { dateStyle: "medium", timeStyle: "short" });

export const formatDate = (iso: string) =>
  new Date(iso).toLocaleDateString("de-DE", { dateStyle: "medium" });

/** Plain display of a possibly missing value, as the detail fields show it. */
export const display = (value: unknown) => String(value ?? "—");

export const plural = (n: number, one: string, many: string) => n + " " + (n === 1 ? one : many);

/** Case-insensitive search key. */
export const fold = (s: string) => s.normalize("NFC").toLocaleLowerCase("de");

export const compareText = new Intl.Collator("de", { sensitivity: "base", numeric: true }).compare;
