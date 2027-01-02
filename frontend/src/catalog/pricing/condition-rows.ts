import type {
  CacheCost,
  Offering,
  Rate,
  RateOverride,
  RateOverrideWhen,
} from "../../api/catalog";
import { label, price, rateUnit } from "../format";
import { contextThreshold, fields } from "../rules";
import {
  calendarDay,
  compareResolutions,
  ruleLabel,
  single,
  weeklySchedule,
} from "./condition-labels";

type PricingView = Pick<
  Offering,
  "tariff" | "prices" | "applied_rules" | "current_rates"
>;
type Entry = { rate: Rate; change: RateOverride };
type Row = {
  title: string;
  detail: string;
  cells: Map<string, string>;
  cache: Map<string, string>;
  current?: boolean;
};

function key(when: RateOverrideWhen) {
  return JSON.stringify(
    fields(when).sort(([a], [b]) => a.localeCompare(b, "en")),
  );
}

function cacheCells(cells: Map<string, string>, cache: CacheCost, prefix = "") {
  if (cache.read != null) cells.set(prefix + "Read", price(cache.read));
  if (typeof cache.write === "string")
    cells.set(prefix + "Write", price(cache.write));
  else if (cache.write)
    for (const [ttl, n] of Object.entries(cache.write))
      cells.set(prefix + "Write · " + ttl, price(n));
  if (cache.storage != null)
    cells.set(prefix + "Storage / h", price(cache.storage));
  if (cache.explicit) cacheCells(cells, cache.explicit, "Explicit ");
}

function charges(row: Row, change: RateOverride, rate: Rate, pivot?: string) {
  const column = pivot
    ? ruleLabel({ [pivot]: change.when[pivot] }).title
    : label(rate.direction);
  if (change.price != null) row.cells.set(column, price(change.price));
  if (change.add != null)
    row.cells.set(column + " add-on", "+" + price(change.add));
  if (change.reasoning != null && change.reasoning !== change.price)
    row.cells.set("Reasoning", price(change.reasoning));
  if (change.cache) cacheCells(row.cache, change.cache);
}

function baseEntries(rates: Rate[]) {
  return rates.map((rate) => ({
    rate,
    change: {
      when: {},
      price: rate.price,
      reasoning: rate.reasoning,
      cache: rate.cache,
    },
  }));
}

// Only split a column into views when every row has a corresponding published rate.
// A partial override must stay attached to its own qualifier.
function split(entries: Entry[], field: "context" | "date") {
  const standard: Entry[] = [],
    other: Entry[] = [];
  const limits = new Set<number | string>();
  for (const { rate, change } of entries) {
    const { [field]: bound, ...when } = change.when;
    if (bound == null) standard.push({ rate, change });
    else {
      const limit =
        field === "context"
          ? contextThreshold({ context: bound })
          : single(bound, "gte");
      if (typeof limit !== "number" && typeof limit !== "string") return;
      limits.add(limit);
      other.push({ rate, change: { ...change, when } });
    }
  }
  if (limits.size !== 1 || standard.length !== other.length) return;
  const signatures = (values: Entry[]) =>
    values
      .map(({ rate, change }) => rate.direction + key(change.when))
      .sort((a, b) => a.localeCompare(b, "en"))
      .join("\n");
  if (signatures(standard) !== signatures(other)) return;
  const [limit] = limits;
  const labels =
    typeof limit === "number"
      ? [
          "Up to " + limit.toLocaleString("en-US"),
          "Over " + limit.toLocaleString("en-US"),
        ]
      : ["Before " + calendarDay(limit), "From " + calendarDay(limit)];
  return { labels, choices: [standard, other], limit };
}

function table(entries: Entry[], model: PricingView) {
  const rates = [...new Set(entries.map((e) => e.rate))];
  const schedule = weeklySchedule(entries[0].change.when);
  const weekly =
    schedule &&
    entries.every(({ change }) => weeklySchedule(change.when) === schedule);
  const pivot =
    rates.length === 1
      ? ["input_video", "generate_audio"].find((k) =>
          entries.every(
            ({ change }) =>
              typeof single(change.when[k], "equals") === "boolean" &&
              change.when.resolution != null,
          ),
        )
      : undefined;
  const rows = new Map<string, Row>();
  const active = (model.applied_rules ?? []).some(
    (rule) => key(rule) === key(entries[0].change.when),
  );
  const values = weekly ? [...entries, ...baseEntries(rates)] : entries;
  for (const { rate, change } of values) {
    const when = { ...change.when };
    if (pivot) delete when[pivot];
    const id = key(when);
    let row = rows.get(id);
    if (!row) {
      const peak = Object.keys(when).length > 0;
      row = { ...ruleLabel(when), cells: new Map(), cache: new Map() };
      if (weekly) {
        row.title = peak ? "Peak" : "Off-peak";
        row.detail = "";
        row.current = !!model.current_rates?.length && peak === active;
      }
      rows.set(id, row);
    }
    charges(row, change, rate, pivot);
  }
  const items = [...rows.values()];
  const cacheKeys = new Set(items.flatMap((row) => [...row.cache.keys()]));
  const sameExplicit = items.every(({ cache }) =>
    ["Read", "Write"].every(
      (k) => cache.has(k) && cache.get(k) === cache.get("Explicit " + k),
    ),
  );
  if (sameExplicit)
    for (const row of items)
      for (const column of ["Read", "Write"])
        row.cache.delete("Explicit " + column);
  if (
    cacheKeys.size === 1 &&
    cacheKeys.has("Read") &&
    items.every((row) => row.cells.size > 0 && row.cells.size <= 2)
  ) {
    for (const row of items) {
      const read = row.cache.get("Read");
      if (read) row.cells.set("Cache read", read);
      row.cache.clear();
    }
  }
  const header = weekly
    ? "Period"
    : entries.every(({ change }) => change.when.resolution != null)
      ? "Resolution"
      : entries.every(
            ({ change }) =>
              change.when.batch ||
              change.when.service_tier ||
              !Object.keys(change.when).length,
          )
        ? "Tier"
        : "Condition";
  if (header === "Resolution")
    items.sort((a, b) => compareResolutions(a.title, b.title));
  return {
    items,
    header,
    schedule: weekly ? schedule : undefined,
    sameExplicit,
    reasoning: entries.some(
      ({ change }) =>
        change.reasoning != null && change.reasoning === change.price,
    ),
  };
}

export function rateGroups(
  model: PricingView,
  view: "conditions" | "route" = "conditions",
) {
  const groups = new Map<string, Entry[]>();
  for (const rate of model.tariff?.rates ?? []) {
    const id = rate.modality + "/" + rateUnit(rate);
    for (const change of rate.overrides ?? []) {
      const threshold = contextThreshold(change.when);
      if (
        rate.modality === "text" &&
        rate.unit === "token" &&
        threshold != null &&
        !change.cache?.explicit &&
        change.cache?.storage == null &&
        model.prices?.tiers?.some((tier) => tier.above_tokens === threshold)
      )
        continue;
      const entries = groups.get(id) ?? [];
      entries.push({ rate, change });
      groups.set(id, entries);
    }
  }
  return [...groups.values()].map((entries) => {
    const { rate } = entries[0];
    const current = model.applied_rules ?? [];
    // Routes have no separate base table. Show the default beside each
    // variant, except for meters which require a matching condition.
    if (view === "route") {
      const rates = [...new Set(entries.map((entry) => entry.rate))];
      entries.unshift(...baseEntries(rates.filter((r) => !r.require_match)));
    }
    const prompts =
      view === "conditions" ? split(entries, "context") : undefined;
    const dated =
      view === "conditions" &&
      entries.some(
        (e) => single(e.change.when, "date") && e.change.price != null,
      )
        ? split(
            [
              ...baseEntries([...new Set(entries.map((e) => e.rate))]),
              ...entries,
            ],
            "date",
          )
        : undefined;
    const bands = prompts ?? dated;
    return {
      name: label(rate.modality),
      unit: rateUnit(rate),
      picker: prompts ? "Prompt size" : "Price period",
      options: bands?.labels,
      selected:
        dated && current.some((r) => single(r.date, "gte") === dated.limit)
          ? 1
          : 0,
      tables: (bands?.choices ?? [entries]).map((view) => table(view, model)),
    };
  });
}
