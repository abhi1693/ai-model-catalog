import type { CacheCost, Multiplier, RateOverride } from "../api/catalog";
import { label, price } from "./format";

export function fields(value: unknown): [string, unknown][] {
  return value !== null && typeof value === "object" && !Array.isArray(value)
    ? Object.entries(value)
    : [];
}

export function contextThreshold(when: unknown) {
  const entries = fields(when);
  if (entries.length !== 1 || entries[0][0] !== "context") return;
  const bounds = fields(entries[0][1]);
  if (
    bounds.length === 1 &&
    bounds[0][0] === "gt" &&
    typeof bounds[0][1] === "number"
  )
    return bounds[0][1];
}

export function modeSettings(mode: unknown, path = ""): string[] {
  const settings = fields(mode).flatMap(([key, value]) => {
    const name =
      !path && key === "body" ? "" : [path, key].filter(Boolean).join(".");
    if (value == null) return [];
    if (typeof value === "object" && !Array.isArray(value))
      return modeSettings(value, name);
    return [name + " = " + valueText(value)];
  });
  return [...new Set(settings)];
}

function valueText(value: unknown): string {
  if (Array.isArray(value)) return value.map(valueText).join(", ");
  if (value !== null && typeof value === "object") return condition(value);
  if (typeof value === "number")
    return value.toLocaleString("en-US", { maximumFractionDigits: 12 });
  return String(value);
}

const operators = new Map([
  ["equals", "="],
  ["gt", ">"],
  ["lt", "<"],
  ["gte", "≥"],
  ["lte", "≤"],
  ["in", "in"],
  ["not_in", "outside"],
]);
export function condition(when: unknown): string {
  return fields(when)
    .map(([key, value]) => {
      if (key === "not") return "Except (" + valueText(value) + ")";
      if (key === "or" && Array.isArray(value))
        return "(" + value.map(valueText).join(" or ") + ")";
      if (key === "and" && Array.isArray(value))
        return value.map(valueText).join(" and ");
      if (
        fields(value).length === 1 &&
        fields(value)[0][0] === "equals" &&
        fields(value)[0][1] === true
      )
        return label(key);
      return (operators.get(key) ?? label(key)) + " " + valueText(value);
    })
    .join(" and ");
}

export function factors(factor: Multiplier["factor"]): string {
  if (typeof factor === "string" || typeof factor === "number")
    return "×" + factor;
  return fields(factor)
    .map(
      ([key, value]) =>
        label(key) +
        " " +
        (typeof value === "object"
          ? factorsByKey(value)
          : "×" + valueText(value)),
    )
    .join(" · ");
}

function factorsByKey(value: unknown): string {
  return fields(value)
    .map(([key, item]) => label(key) + " ×" + valueText(item))
    .join(", ");
}

function cacheText(cache: CacheCost, prefix = ""): string[] {
  const parts: string[] = [];
  if (cache.read != null)
    parts.push(prefix + "cache read " + price(cache.read));
  if (cache.storage != null)
    parts.push(prefix + "cache storage " + price(cache.storage));
  if (typeof cache.write === "string")
    parts.push(prefix + "cache write " + price(cache.write));
  else if (cache.write)
    for (const [ttl, amount] of Object.entries(cache.write))
      parts.push(prefix + "cache write " + ttl + " " + price(amount));
  if (cache.explicit) parts.push(...cacheText(cache.explicit, "explicit "));
  return parts;
}

export function charges(
  rule: Pick<RateOverride, "price" | "reasoning" | "cache">,
) {
  return [
    ...(rule.price != null ? [price(rule.price)] : []),
    ...(rule.reasoning != null ? ["reasoning " + price(rule.reasoning)] : []),
    ...(rule.cache ? cacheText(rule.cache) : []),
  ].join(", ");
}
