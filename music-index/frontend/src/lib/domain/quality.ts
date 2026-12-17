import type { Track } from "../api/types";
import { kbps } from "./format";

export type QualityKey = "lossless" | "high" | "middle" | "standard" | "low" | "unknown";
export type ChartColor = "gray" | "lime" | "purple" | "blue" | "orange" | "teal";

const QUALITY: [QualityKey, string, ChartColor][] = [
  ["lossless", "Verlustfrei", "teal"],
  ["high", "> 192 kb/s", "blue"],
  ["middle", "161–192 kb/s", "lime"],
  ["standard", "129–160 kb/s", "purple"],
  ["low", "≤ 128 kb/s", "orange"],
  ["unknown", "Unbekannt", "gray"],
];

export function qualityKey(t: Track): QualityKey {
  if (t.lossless) return "lossless";
  const rate = kbps(t.bitrate_bps);
  if (!rate) return "unknown";
  return rate > 192 ? "high" : rate > 160 ? "middle" : rate > 128 ? "standard" : "low";
}

export interface QualityBucket {
  key: QualityKey;
  label: string;
  color: ChartColor;
  count: number;
}

/** Non-empty buckets in fixed order. A lossy bucket with a single bitrate is named after it. */
export function qualityBuckets(local: readonly Track[]): QualityBucket[] {
  const buckets: QualityBucket[] = [];
  for (const [key, name, color] of QUALITY) {
    const group = local.filter((t) => qualityKey(t) === key);
    if (!group.length) continue;
    const rates = new Set(group.map((t) => kbps(t.bitrate_bps)));
    const exact = rates.size === 1 && key !== "lossless" && key !== "unknown";
    buckets.push({ key, color, count: group.length, label: exact ? kbps(group[0]!.bitrate_bps) + " kb/s" : name });
  }
  return buckets;
}

export interface RingSegment {
  color: ChartColor;
  dasharray: string;
  dashoffset: number;
}

/** Donut segments on a circle with pathLength 100, with a small gap between parts. */
export function ringSegments(buckets: readonly QualityBucket[], total: number): RingSegment[] {
  let offset = 0;
  return buckets.map(({ color, count }) => {
    const part = (count * 100) / total;
    const gap = part === 100 ? 0 : Math.min(part * 0.25, 0.65);
    const segment = { color, dasharray: part - gap + " " + (100 - part + gap), dashoffset: -offset };
    offset += part;
    return segment;
  });
}
