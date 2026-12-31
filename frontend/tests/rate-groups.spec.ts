import { expect, test } from "./fixtures";
import type { Offering, Rate, RateOverride } from "../src/api/catalog";
import { rateGroups } from "../src/catalog/pricing/condition-rows";

function listing(override: RateOverride): Offering {
  const input: Rate = {
    modality: "text",
    direction: "input",
    price: "1",
    quantity: 1000000,
    unit: "token",
    overrides: [override],
  };
  return {
    name: "Example",
    upstream_id: "example",
    provider: "sample",
    provider_name: "Sample",
    source: "https://example.org",
    status: "listed",
    tariff: { rates: [input] },
  };
}

test("an unverified calendar must not imply that the off-peak rate is current", () => {
  const when = {
    utc_days: { in: ["mon", "tue", "wed", "thu", "fri"] },
    any: [
      {
        all: [{ utc_hours: { gte: "01:00" } }, { utc_hours: { lt: "04:00" } }],
      },
    ],
    not: { holiday: { equals: "CN" } },
  };
  const model = listing({ when, price: "2" });
  const active = (row: Offering) =>
    rateGroups(row)[0]
      .tables[0].items.filter((item) => item.current)
      .map((item) => item.title);
  expect(active({ ...model, current_rates: [] })).toEqual([]);
  const rates = model.tariff!.rates;
  expect(active({ ...model, current_rates: rates })).toEqual(["Off-peak"]);
  expect(
    active({ ...model, current_rates: rates, applied_rules: [when] }),
  ).toEqual(["Peak"]);
});

test("an explicit read rate alone does not promise matching cache writes", () => {
  const first = listing({
    when: { batch: { equals: true } },
    price: "0.50",
    cache: { read: "0", write: "1", explicit: { read: "0" } },
  });
  const table = rateGroups(first)[0].tables[0];
  expect(table.sameExplicit).toBe(false);
  expect(table.items[0].cache.get("Explicit Read")).toBe("$0.00");
  const second = listing({
    when: { batch: { equals: true } },
    price: "0.50",
    cache: { read: "0", write: "1", explicit: { read: "0", write: "1" } },
  });
  const compact = rateGroups(second)[0].tables[0];
  expect(compact.sameExplicit).toBe(true);
  expect([...compact.items[0].cache.keys()]).toEqual(["Read", "Write"]);
});
