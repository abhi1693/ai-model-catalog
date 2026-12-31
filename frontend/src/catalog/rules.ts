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
    (bounds[0][0] === "gt" || bounds[0][0] === "gte") &&
    typeof bounds[0][1] === "number"
  )
    return bounds[0][1] - (bounds[0][0] === "gte" ? 1 : 0);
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
  ["min_items", "≥"],
]);
function clockBound(value: unknown, op: string) {
  const [clock] = fields(value);
  if (clock?.[0] !== "utc_hours") return;
  const [bound] = fields(clock[1]);
  if (bound?.[0] === op && typeof bound[1] === "string") return bound[1];
}

export function condition(when: unknown): string {
  return fields(when)
    .map(([key, value]) => {
      if (key === "not") return "excluding " + valueText(value);
      if (key === "utc_days") {
        const days = fields(value)[0]?.[1];
        if (Array.isArray(days)) {
          if (days.join(",") === "mon,tue,wed,thu,fri") return "Monday–Friday";
          if (days.join(",") === "sat,sun") return "Weekends";
          return days.map(valueText).map(label).join(", ");
        }
      }
      if (key === "utc_hours") return "UTC " + valueText(value);
      if (key === "holiday" && fields(value)[0]?.[1] === "CN")
        return "Chinese public holidays";
      if (key === "any" && Array.isArray(value))
        return "(" + value.map(valueText).join(" or ") + ")";
      if (key === "all" && Array.isArray(value)) {
        const start = clockBound(value[0], "gte"),
          end = clockBound(value[1], "lt");
        if (value.length === 2 && start && end)
          return start + "–" + end + " UTC";
        return value.map(valueText).join(" and ");
      }
      if (
        fields(value).length === 1 &&
        fields(value)[0][0] === "equals" &&
        fields(value)[0][1] === true
      )
        return label(key);
      return (operators.get(key) ?? label(key)) + " " + valueText(value);
    })
    .join(" · ");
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
    .map(
      ([key, item]) =>
        label(key) +
        (typeof item === "object"
          ? " " + factorsByKey(item)
          : " ×" + valueText(item)),
    )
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
  rule: Pick<RateOverride, "price" | "reasoning" | "cache" | "add">,
) {
  return [
    ...(rule.add != null ? ["+" + price(rule.add)] : []),
    ...(rule.price != null ? [price(rule.price)] : []),
    ...(rule.reasoning != null ? ["reasoning " + price(rule.reasoning)] : []),
    ...(rule.cache ? cacheText(rule.cache) : []),
  ].join(", ");
}
