import assert from "node:assert/strict";
import test from "node:test";
import { nextPriceCheck } from "../../src/catalog/pricing/expiry";
import { minimumUnit, rateUnit } from "../../src/catalog/format";
import {
  adjustmentLabel,
  calendarDay,
  ruleLabel,
  weeklySchedule,
} from "../../src/catalog/pricing/condition-labels";
import { rateGroups } from "../../src/catalog/pricing/condition-rows";
import { usageFields } from "../../src/catalog/pricing/usage";
import { charges, condition, factors } from "../../src/catalog/rules";
import { model, rate } from "./models";

const weekends = { in: ["sat", "sun"] };
const midnight = { utc_hours: { gte: "00:00" } };
const end = { utc_hours: { lt: "04:00" } };

void test("render valid UTC ranges without guessing missing or extra boundaries", () => {
  assert.equal(calendarDay("invalid"), "invalid");
  assert.equal(condition({ utc_days: weekends }), "Weekends");
  assert.equal(condition({ utc_days: { in: ["mon", "wed"] } }), "Mon, Wed");
  assert.equal(condition({ utc_days: {} }), "Utc days ");
  assert.equal(condition({ holiday: {} }), "Holiday ");
  assert.equal(condition({ all: [midnight, end] }), "00:00–04:00 UTC");
  assert.equal(condition({ all: [midnight] }), "UTC ≥ 00:00");
  assert.equal(
    condition({ all: [end, midnight] }),
    "UTC < 04:00 and UTC ≥ 00:00",
  );
  assert.equal(
    condition({ all: [{ utc_hours: {} }, end] }),
    "UTC  and UTC < 04:00",
  );
  assert.equal(
    condition({ all: [{}, { batch: { equals: true } }] }),
    " and Batch",
  );
  const weekly = { utc_days: weekends, any: [{ all: [midnight, end] }] };
  assert.equal(weeklySchedule(weekly), "Weekends · 00:00–04:00 UTC");
  assert.equal(
    weeklySchedule({ ...weekly, batch: { equals: true } }),
    undefined,
  );
  assert.equal(weeklySchedule({ ...weekly, any: [midnight] }), undefined);
  assert.equal(weeklySchedule({ ...weekly, any: [] }), undefined);
});

void test("describe provider options and effective periods in the rate table", () => {
  const date = "2027-01-02";
  assert.equal(ruleLabel({ date: { lt: date } }).title, "Before Jan 2, 2027");
  assert.equal(ruleLabel({ date: { gte: date } }).title, "From Jan 2, 2027");
  assert.equal(
    ruleLabel({ date: { equals: date } }).title,
    "Date · 2027-01-02",
  );
  assert.equal(
    ruleLabel({ duration: { gt: 15 } }).title,
    "Duration > 15 seconds",
  );
  assert.equal(ruleLabel({ mode: { equals: "std" } }).title, "Standard");
  assert.equal(ruleLabel({ mode: { equals: "pro" } }).title, "Pro");
  assert.equal(
    ruleLabel({ streaming: { equals: false } }).title,
    "No streaming",
  );
  assert.equal(
    ruleLabel({ not: { region: { equals: "global" } } }).title,
    "Regional processing",
  );
  assert.equal(
    ruleLabel({ input_video: { equals: false } }).title,
    "Without input video",
  );
  assert.equal(
    ruleLabel({ generate_audio: { equals: true } }).title,
    "With audio",
  );
  const any = [{ date: { gt: date } }, { date: { equals: date }, ...midnight }];
  assert.equal(ruleLabel({ any }).title, "From Jan 2, 2027 at 00:00 UTC");
  assert.equal(
    ruleLabel({ not: { any } }).title,
    "Before Jan 2, 2027 at 00:00 UTC",
  );
  assert.match(
    ruleLabel({ any: [any[0], { date: { equals: date }, ...end }] }).title,
    / or /,
  );
});

void test("retain zero, nested cache charges and distinct reasoning rates", () => {
  const factor = {
    text: {
      input: { cache: { read: "0.5", write: 0.5 } },
      output: { price: 2 },
    },
  };
  assert.equal(
    factors(factor),
    "Text Input Cache Read ×0.5, Write ×0.5, Output Price ×2",
  );
  assert.equal(
    adjustmentLabel(factor, "tokens"),
    "50% off text cache reads and cache writes · 2× text output",
  );
  assert.equal(
    adjustmentLabel({ text: { price: 1 } }, "tokens"),
    "1× text rates",
  );
  assert.equal(
    charges({
      cache: {
        read: "0",
        storage: "3",
        write: { "5m": "1.5" },
        explicit: { write: "2" },
      },
    }),
    "cache read $0.00, cache storage $3.00, cache write 5m $1.50, explicit cache write $2.00",
  );
  const entry = rate({
    overrides: [
      {
        when: { service_tier: { equals: "fast" } },
        price: "3",
        reasoning: "4",
      },
    ],
  });
  const [group] = rateGroups(model({ tariff: { rates: [entry] } }));
  assert.equal(group.tables[0].items[0].cells.get("Reasoning"), "$4.00");
  assert.equal(
    rateUnit(rate({ quantity: 1000, unit: "search" })),
    "1,000 searches",
  );
});

void test("split only matching condition tables and select the effective period", () => {
  const fast = { service_tier: { equals: "fast" } };
  const dated = { date: { gte: "2027-01-01" } };
  const groups = rateGroups(
    model({
      applied_rules: [dated],
      tariff: { rates: [rate({ overrides: [{ when: dated, price: "2" }] })] },
    }),
  );
  assert.deepEqual(groups[0].options, [
    "Before Jan 1, 2027",
    "From Jan 1, 2027",
  ]);
  assert.equal(groups[0].selected, 1);
  for (const when of [
    { context: { gt: 1000 } },
    { context: { lt: 1000 } },
    { date: { lt: "2027-01-01" } },
  ]) {
    const [group] = rateGroups(
      model({
        tariff: {
          rates: [
            rate({
              overrides: [
                { when: fast, price: "0.5" },
                { when, price: "2" },
              ],
            }),
          ],
        },
      }),
    );
    assert.equal(group.options, undefined);
    assert.equal(group.tables[0].items.length, 2);
  }
  assert.deepEqual(rateGroups(model({ tariff: { rates: [rate()] } })), []);
});

void test("derive estimator fields from charges, overrides and all route rules", () => {
  const text = rate({
    overrides: [
      {
        when: { context: { gt: 100 } },
        cache: { explicit: { read: "0", storage: "1", write: { "5m": "2" } } },
      },
    ],
  });
  const media = rate({
    modality: "image",
    overrides: [
      { when: { quality: { in: ["high", "low", 3] } }, cache: { read: "1" } },
    ],
  });
  const audio = rate({
    modality: "audio",
    direction: "output",
    unit: "minute",
    multipliers: [
      { when: { keyterms_prompt: { min_items: 2 } }, factor: "1.2" },
    ],
  });
  const data = usageFields([
    model({
      routes: [
        {
          id: "us",
          source: "https://example.org/us",
          tariff: {
            rates: [text, media, audio],
            multipliers: [
              {
                when: { not: { region: { equals: "global" } } },
                factor: "1.2",
              },
            ],
          },
        },
        { id: "eu", source: "https://example.org/eu" },
      ],
    }),
  ]);
  assert.equal(data.explicit, true);
  assert.deepEqual(data.durations, ["5m"]);
  assert.deepEqual(
    [...(data.dimensions.get("quality") ?? [])],
    ["high", "low"],
  );
  assert.deepEqual(
    [...(data.dimensions.get("region") ?? [])],
    ["global", "regional"],
  );
  assert.ok(data.inputs.some(([name]) => name === "audio_output_seconds"));
  assert.deepEqual(
    data.extra.map(([name]) => name),
    [
      "cache_read_tokens",
      "cache_write_tokens",
      "storage_token_hours",
      "image_cached_tokens",
      "context_tokens",
      "keyterms_prompt",
    ],
  );
  const fallback = usageFields([
    model({
      prices: {
        input: "2",
        output: "3",
        cache_read: "0",
        cache_write: "2",
        reasoning: "4",
      },
    }),
  ]);
  assert.deepEqual(
    fallback.extra.map(([name]) => name),
    ["cache_read_tokens", "cache_write_tokens", "reasoning_tokens"],
  );
  assert.deepEqual(usageFields([model()]).defaults, { requests: 1 });
  const timed = usageFields([
    model({
      tariff: {
        rates: [rate({ modality: "audio", direction: "input", unit: "hour" })],
      },
    }),
  ]);
  assert.deepEqual(timed.defaults, { requests: 1, audio_input_seconds: 1 });
});

void test("payment windows and cache supplements keep their conditions", () => {
  assert.equal(
    ruleLabel({ completion_window: { equals: "2h" } }).title,
    "2h completion",
  );
  assert.equal(
    ruleLabel({ batch: { equals: false }, streaming: { equals: false } }).title,
    "No batch or streaming",
  );
  assert.equal(adjustmentLabel({ image: 1.5 }, "rates"), "+50% on image rates");
  const cache = {
    read: "0",
    write: "1",
    storage: "2",
    explicit: { read: "0.5", write: "3" },
  };
  const [group] = rateGroups(
    model({
      tariff: {
        rates: [
          rate({
            unit: "token",
            overrides: [
              { when: { context: { gte: 1001 } }, add: "0.5", cache },
              {
                when: { context: { gt: 500 } },
                price: "1",
                cache: { write: { "5m": "1" } },
              },
              { when: { context: { gt: 250 } }, price: "0.8" },
            ],
          }),
        ],
      },
      prices: {
        input: "0.5",
        output: "1",
        tiers: [{ above_tokens: 250, input: "0.8", output: "1" }],
      },
    }),
  );
  const rows = group.tables[0].items;
  assert.equal(rows.length, 2);
  assert.equal(rows[0].cache.get("Storage / h"), "$2.00");
  assert.equal(rows[0].cache.get("Explicit Write"), "$3.00");
  assert.equal(rows[0].cells.get("Input add-on"), "+$0.50");
  assert.equal(rows[1].cache.get("Write · 5m"), "$1.00");
});

void test("weekly rows mark the matching period and fold a single cache read into the table", () => {
  const active = { utc_days: weekends, any: [{ all: [midnight, end] }] };
  const input = rate({
    cache: { read: "0.2" },
    overrides: [{ when: active, price: "2", cache: { read: "0.4" } }],
  });
  const [group] = rateGroups(
    model({
      tariff: { rates: [input] },
      current_rates: [input],
      applied_rules: [active],
    }),
  );
  const [peak, base] = group.tables[0].items;
  assert.equal(peak.title, "Peak");
  assert.equal(peak.current, true);
  assert.equal(peak.cells.get("Cache read"), "$0.40");
  assert.equal(base.title, "Off-peak");
  assert.equal(base.current, false);
  assert.equal(base.cells.get("Cache read"), "$0.20");
});

void test("usage distinguishes prior daily and monthly allowances for web and Maps", () => {
  const data = usageFields([
    model({
      tariff: {
        rates: [
          rate({
            modality: "web_search",
            direction: "request",
            unit: "search",
            included_monthly: 500,
            quantity: 1000,
          }),
          rate({
            modality: "maps_search",
            direction: "request",
            unit: "search",
            included_monthly: 300,
            quantity: 1000,
          }),
          rate({
            modality: "web_search",
            direction: "request",
            unit: "grounded_prompt",
            included_daily: 100,
            quantity: 1000,
          }),
          rate({
            modality: "maps_search",
            direction: "request",
            unit: "grounded_prompt",
            included_daily: 200,
            quantity: 1000,
          }),
          rate({ modality: "audio", cache: { read: "0.1" }, reasoning: "2" }),
        ],
        multipliers: [
          {
            when: {
              all: [
                { not: { streaming: { equals: true } } },
                { service_tier: { equals: "fast" } },
              ],
            },
            factor: "1.5",
          },
        ],
      },
    }),
  ]);
  assert.deepEqual(
    data.extra.map(([key]) => key),
    [
      "audio_cached_tokens",
      "reasoning_tokens",
      "searches_used",
      "maps_searches_used",
      "grounded_prompts_used",
      "maps_grounded_prompts_used",
    ],
  );
  assert.ok(data.dimensions.get("service_tier")?.has("fast"));
  assert.ok(data.dimensions.has("streaming"));
});

void test("a video pivot consistently labels published variants", () => {
  const [group] = rateGroups(
    model({
      tariff: {
        rates: [
          rate({
            modality: "video",
            direction: "output",
            unit: "second",
            quantity: 1,
            overrides: [true, false].map((value) => ({
              when: {
                resolution: { equals: "720p" },
                input_video: { equals: value },
              },
              price: value ? "0.15" : "0.20",
            })),
          }),
        ],
      },
    }),
  );
  const [row] = group.tables[0].items;
  assert.equal(row.title, "720p");
  assert.equal(row.cells.get("With input video"), "$0.15");
  assert.equal(row.cells.get("Without input video"), "$0.20");
});

void test("recheck the first scheduled price to expire, with a bounded retry on clock skew", () => {
  const at = Date.parse("2027-01-04T00:59:59Z");
  const first = model({ valid_until: "2027-01-04T01:00:00Z" });
  const later = model({ valid_until: "2027-01-04T02:00:00Z" });
  assert.equal(nextPriceCheck([later, model(), first], at), 1000);
  assert.equal(nextPriceCheck([later, model()], at), 30 * 60_000);
  assert.equal(nextPriceCheck(undefined, at), 30 * 60_000);
  assert.equal(nextPriceCheck([first], at + 1000), 60_000);
});

void test("OCR pages and video processing use distinct workload units", () => {
  const pages = rate({
    modality: "document",
    direction: "input",
    unit: "page",
    quantity: 1000,
  });
  const video = rate({
    modality: "video",
    direction: "output",
    unit: "megapixel_second",
    quantity: 1,
    require_match: true,
    overrides: [{ price: "0.05", when: { mode: { equals: "creative" } } }],
  });
  const ocr = usageFields([model({ tariff: { rates: [pages] } })]);
  assert.deepEqual(ocr.defaults, { requests: 1, pages: 1 });
  assert.equal(rateUnit(pages), "1,000 pages");
  assert.equal(rateUnit(rate()), "1M tokens");
  assert.equal(minimumUnit(rate({ minimum: "64" })), "tokens");
  const scale = usageFields([model({ tariff: { rates: [video] } })]);
  assert.deepEqual(scale.defaults, { requests: 1, video_megapixel_seconds: 1 });
  assert.ok(scale.dimensions.get("mode")?.has("creative"));
  assert.equal(rateUnit(video), "megapixel-second");
});

void test("the calculator and rate table order resolutions by size without rewriting provider values", () => {
  const dimensions = ["4K HDR", "480p", "1080p", "720p", "4K", "1.5k", "2k"];
  const item = model({
    tariff: {
      rates: [
        rate({
          modality: "video",
          unit: "second",
          direction: "output",
          quantity: 1,
          overrides: dimensions.map((resolution, i) => ({
            when: { resolution: { equals: resolution } },
            price: String(i + 1),
          })),
        }),
      ],
    },
  });
  const sizes = ["480p", "720p", "1080p", "1.5k", "2k", "4K", "4K HDR"];
  assert.deepEqual(
    [...(usageFields([item]).dimensions.get("resolution") ?? [])],
    sizes,
  );
  const rows = rateGroups(item)[0].tables[0].items;
  assert.deepEqual(
    rows.map((r) => r.title),
    sizes,
  );
  assert.ok([...rows[1].cells.values()].includes("$4.00"));
  const input = model({
    tariff: {
      rates: [
        rate({
          overrides: [
            {
              when: {
                input_resolution: {
                  in: ["up to 4K", "up to 1080p", "up to 720"],
                },
              },
              price: "1",
            },
          ],
        }),
      ],
    },
  });
  assert.deepEqual(
    [...(usageFields([input]).dimensions.get("input_resolution") ?? [])],
    ["up to 720", "up to 1080p", "up to 4K"],
  );
});

void test("text-to-image quotes start with one output and no optional input image", () => {
  const input = rate({
    modality: "image",
    unit: "megapixel",
    quantity: 1,
    direction: "input",
  });
  const output = rate({ ...input, direction: "output", minimum: "1" });
  const { defaults } = usageFields([
    model({ tariff: { rates: [input, output] } }),
  ]);
  assert.deepEqual(defaults, { requests: 1, megapixels: 1 });
});

void test("tile-step estimates ask for dimensions separately without inventing a workload", () => {
  const output = rate({
    modality: "image",
    direction: "output",
    unit: "tile_512_step",
    quantity: 1,
  });
  const editor = usageFields([
    model({
      tariff: { rates: [output, rate({ ...output, direction: "input" })] },
    }),
  ]);
  assert.deepEqual(editor.defaults, { requests: 1 });
  assert.deepEqual(
    editor.inputs.map(([name]) => name),
    ["output_tiles", "input_tiles", "diffusion_steps"],
  );
  assert.equal(rateUnit(output), "512 × 512 tile per step");
  assert.equal(
    rateUnit(rate({ ...output, unit: "tile_512" })),
    "512 × 512 tile",
  );
});
