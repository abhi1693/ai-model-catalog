import type { Estimate, Offering } from "../../api/catalog";

export const refreshInterval = 30 * 60_000;

export function nextPriceCheck(
  rows: readonly (Offering | Estimate)[] = [],
  now = Date.now(),
) {
  let delay = refreshInterval;
  for (const row of rows) {
    if (!row.valid_until) continue;
    const remaining = Date.parse(row.valid_until) - now;
    // A slow response or a client clock ahead of the server must not cause a retry loop.
    delay = Math.min(delay, remaining > 0 ? remaining : 60_000);
  }
  return delay;
}
