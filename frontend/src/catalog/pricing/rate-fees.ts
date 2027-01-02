import type { CacheRatesWrite, Rate } from "../../api/catalog";
import { label, price } from "../format";

export function timeRates(write?: CacheRatesWrite) {
  return write && typeof write === "object" ? write : {};
}

export function rateFees(rate: Rate) {
  const fees = new Map<string, string>();
  if (rate.additional_unit_price != null) {
    fees.set("First output MP", price(rate.price));
    fees.set("Additional output MP", price(rate.additional_unit_price));
    return fees;
  }
  fees.set(
    label(rate.direction),
    (rate.require_match ? "From " : "") + price(rate.price),
  );
  const cache = rate.cache;
  if (cache?.read != null) fees.set("Cache read", price(cache.read));
  if (typeof cache?.write === "string")
    fees.set("Cache write", price(cache.write));
  for (const [ttl, amount] of Object.entries(timeRates(cache?.write)))
    fees.set("Cache write · " + ttl, price(amount));
  if (rate.reasoning != null) fees.set("Reasoning", price(rate.reasoning));
  if (rate.included_daily != null)
    fees.set(
      "Included",
      rate.included_daily.toLocaleString("en-US") + " per day",
    );
  if (rate.included_monthly != null)
    fees.set(
      "Included",
      rate.included_monthly.toLocaleString("en-US") + " per month (shared)",
    );
  return fees;
}
