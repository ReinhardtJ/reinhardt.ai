/** Fisher–Yates with a small LCG, so a fixed seed gives a stable order. */
export function shuffle<T>(values: readonly T[], seed = Math.random() * 4294967296): T[] {
  const result = [...values];
  for (let i = result.length - 1; i > 0; i--) {
    seed = (Math.imul(seed, 1664525) + 1013904223) >>> 0;
    const j = Math.floor((seed / 4294967296) * (i + 1));
    [result[i], result[j]] = [result[j]!, result[i]!];
  }
  return result;
}
