import type { Multiplier, RateOverrideWhen } from "../../api/catalog";
import { label } from "../format";
import { condition, fields } from "../rules";

function resolutionSize(value: string) {
  const size = /^(?:up to )?(\d+(?:\.\d+)?)(k)?/i.exec(value);
  if (!size) return 0;
  return Number(size[1]) * (size[2] ? 1000 : 1);
}

export function compareResolutions(a: string, b: string) {
  return (
    resolutionSize(a) - resolutionSize(b) ||
    a.localeCompare(b, "en", { numeric: true })
  );
}

export function single(value: unknown, key: string) {
  const entries = fields(value);
  if (entries.length === 1 && entries[0][0] === key) return entries[0][1];
}

export function calendarDay(day: string) {
  const date = new Date(day + "T00:00Z");
  if (Number.isNaN(date.getTime())) return day;
  return date.toLocaleDateString("en-US", {
    timeZone: "UTC",
    month: "short",
    day: "numeric",
    year: "numeric",
  });
}

// A provider can express an instant as "after that date OR that day from HH:MM".
function cutover(window: unknown) {
  if (!Array.isArray(window) || window.length !== 2) return;
  const date = single(single(window[0], "date"), "gt");
  const bounds = fields(window[1]);
  if (typeof date !== "string" || bounds.length !== 2) return;
  const day = bounds.find(([k]) => k === "date")?.[1];
  const clock = bounds.find(([k]) => k === "utc_hours")?.[1];
  const time = single(clock, "gte");
  if (single(day, "equals") === date && typeof time === "string")
    return calendarDay(date) + " at " + time + " UTC";
}

export function weeklySchedule(when: RateOverrideWhen) {
  const days = single(when.utc_days, "in");
  const intervals = when.any;
  if (!Array.isArray(days) || !Array.isArray(intervals) || !intervals.length)
    return;
  if (Object.keys(when).some((k) => !["not", "utc_days", "any"].includes(k)))
    return;
  const hours = intervals.map(condition);
  if (!hours.every((hour) => /^\d\d:\d\d–\d\d:\d\d UTC$/.test(hour))) return;
  return [
    condition({ utc_days: when.utc_days }),
    hours.map((h) => h.slice(0, -4)).join(" and ") + " UTC",
    when.not && "except " + condition(when.not),
  ]
    .filter(Boolean)
    .join(" · ");
}

function part(key: string, value: unknown) {
  const equals = single(value, "equals");
  if (key === "not" && single(single(value, "region"), "equals") === "global")
    return "Regional processing";
  if (key === "generate_audio") return equals ? "With audio" : "Without audio";
  if (key === "input_video")
    return equals ? "With input video" : "Without input video";
  if (key === "duration") return condition({ duration: value }) + " seconds";
  if (key === "mode" && typeof equals === "string")
    return equals === "std" ? "Standard" : label(equals);
  if (key === "service_tier" && typeof equals === "string")
    return label(equals);
  if (key === "region" && typeof equals === "string")
    return equals.toUpperCase() + " region";
  if (key === "completion_window" && typeof equals === "string")
    return equals + " completion";
  if (key === "resolution" && typeof equals === "string") return equals;
  if (key === "date") {
    const from = single(value, "gte"),
      before = single(value, "lt");
    if (typeof from === "string") return "From " + calendarDay(from);
    if (typeof before === "string") return "Before " + calendarDay(before);
  }
  if (key === "any" || key === "not") {
    const at = cutover(key === "any" ? value : single(value, "any"));
    if (at) return (key === "any" ? "From " : "Before ") + at;
  }
  if (equals === false) return "No " + label(key).toLowerCase();
  if (typeof equals === "string")
    return label(key) + " · " + equals.replaceAll("_", " ");
  return condition({ [key]: value });
}

export function ruleLabel(when: RateOverrideWhen) {
  const noBatch =
    single(when.batch, "equals") === false &&
    single(when.streaming, "equals") === false;
  const parts = fields(when)
    .filter(([k]) => !(noBatch && (k === "batch" || k === "streaming")))
    .map(([k, v]) => part(k, v));
  if (noBatch) parts.push("No batch or streaming");
  return { title: parts[0] ?? "Standard", detail: parts.slice(1).join(" · ") };
}

function adjustment(value: string | number, scope: string) {
  const n = Number(value);
  if (n >= 2 || n === 1) return value + "× " + scope;
  const percent = Math.abs(n - 1).toLocaleString("en-US", {
    style: "percent",
    maximumFractionDigits: 8,
  });
  return n < 1 ? percent + " off " + scope : "+" + percent + " on " + scope;
}

export function adjustmentLabel(factor: Multiplier["factor"], scope: string) {
  if (typeof factor === "string") return adjustment(factor, scope);
  const prices = new Map<string, string[]>();
  function collect(value: unknown, path: string[]) {
    for (const [name, child] of fields(value)) {
      if (typeof child === "object") collect(child, [...path, name]);
      else if (typeof child === "string" || typeof child === "number") {
        const key = String(child);
        const unit = [...path, name]
          .slice(1)
          .filter((k) => k !== "price")
          .join(" ")
          .replace("input cache read", "cache reads")
          .replace("input cache write", "cache writes");
        prices.set(key, [...(prices.get(key) ?? []), unit || "rates"]);
      }
    }
  }
  return fields(factor)
    .map(([modality, value]) => {
      const category = modality.replaceAll("_", " ");
      if (typeof value === "string" || typeof value === "number")
        return adjustment(value, category + " rates");
      prices.clear();
      collect(value, [modality]);
      return [...prices]
        .map(([n, parts]) =>
          adjustment(
            n,
            category + " " + new Intl.ListFormat("en-GB").format(parts),
          ),
        )
        .join(" · ");
    })
    .join(" · ");
}
