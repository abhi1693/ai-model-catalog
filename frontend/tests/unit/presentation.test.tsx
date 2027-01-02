import "./next-env";
import assert from "node:assert/strict";
import test from "node:test";
import type { ReactNode } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type {
  Change,
  ChangePage,
  Offering,
  Source,
  Tariff,
} from "../../src/api/catalog";
import { CapabilityIcon } from "../../src/catalog/browse/capability-icon";
import { ProviderIcon } from "../../src/catalog/providers/provider-icon";
import { Activity, timestamp } from "../../src/catalog/changes/activity";
import { Changes } from "../../src/catalog/changes/changes";
import { ListingSource } from "../../src/catalog/details/listing-source";
import { ModelArticle } from "../../src/catalog/details/model-article";
import { ModelSupport } from "../../src/catalog/details/model-support";
import { Specifications } from "../../src/catalog/details/specifications";
import { describe } from "../../src/catalog/format";
import { policyLinks } from "../../src/catalog/footer/policies/links";
import { modelText } from "../../src/catalog/markdown";
import {
  CostCalculator,
  WorkloadEditor,
} from "../../src/catalog/pricing/calculator";
import { PricingConditions } from "../../src/catalog/pricing/conditions";
import { PriceSources, RateNotes } from "../../src/catalog/pricing/evidence";
import { RateCell } from "../../src/catalog/pricing/rate-cell";
import { ModelPricing } from "../../src/catalog/pricing/model-pricing";
import { PriceAttribution } from "../../src/catalog/pricing/price-attribution";
import { model, provider, rate } from "./models";

const site = "https://example.org";
const api = "https://api.example.org";
const stale = { ...provider, stale: true };

void test("an estimate distinguishes reviewed prices from independently sourced route charges", () => {
  const item = model({
    price_source: provider.url,
    price_review: {
      reason: "Temporary correction",
      reviewed: "2027-01-01",
      expires: "2027-01-10",
    },
  });
  const source = {
    ...provider,
    origin: "official",
    provider: item.provider,
  } satisfies Source;
  const route = { ...source, name: "Regional rates", url: site + "/regional" };
  const credit = (chargeSource: string) =>
    render(
      <PriceAttribution
        model={item}
        sources={[source, route]}
        chargeSource={chargeSource}
      />,
    );
  const correction = credit(provider.url);
  assert.match(correction, /Reviewed price/);
  assert.doesNotMatch(correction, /Third party|Official|Checked/);
  assert.match(credit(route.url), /Official.*Regional rates.*Checked/);
  assert.doesNotMatch(
    credit(site + "/unknown"),
    /Third party|Official|Reviewed price|Checked/,
  );
});

void test("a listing without publisher metadata links to the host without claiming verification", () => {
  const url = "https://router.huggingface.co/v1/models";
  for (const preview of [true, false]) {
    const html = render(
      <ListingSource
        model={model({ source: url })}
        sources={[provider]}
        preview={preview}
      />,
    );
    assert.ok(html.includes(`href="${url}"`));
    assert.match(html, />Model listing on router\.huggingface\.co</);
    assert.doesNotMatch(html, /Official|Third party|<time|>https:/);
  }
});

void test("a missing or invalid listing URL does not create a broken link", () => {
  for (const source of ["", "https://", "directory"]) {
    const html = render(
      <ListingSource model={model({ source })} sources={[]} preview />,
    );
    assert.match(html, /Full specs/);
    assert.match(html, /Unavailable/);
    assert.doesNotMatch(html, /target="_blank"/);
  }
});

void test("show the official price even when a directory supplies the listing", () => {
  const url = "https://platform.claude.com/docs/en/about-claude/pricing.md";
  const item = model({
    provider: "anthropic",
    upstream_id: "claude-haiku-4-5",
    prices: { input: "1", output: "5" },
    price_source: url,
  });
  const sources = [
    { ...provider, name: "Models.dev", origin: "third_party" },
    {
      ...stale,
      name: "Anthropic pricing",
      checked_at: "2027-01-02T11:31:00Z",
      url,
      provider: "anthropic",
      origin: "official",
    },
  ] satisfies Source[];
  for (const close of [undefined, () => {}]) {
    const html = render(
      <ModelArticle
        model={item}
        sources={sources}
        close={close}
        sidebar={
          close ? undefined : <Specifications model={item} sources={sources} />
        }
      />,
    );
    assert.match(html, /Current price source/);
    assert.match(html, /Official.*Anthropic pricing.*Stale.*11:31 UTC/);
    assert.match(html, /Listing source.*Third party.*Models.dev/);
  }
});
const peak = {
  utc_days: { in: ["sat", "sun"] },
  any: [
    { all: [{ utc_hours: { gte: "10:00" } }, { utc_hours: { lt: "12:00" } }] },
  ],
};
const regional = { region: { equals: "us" } };
const tariff: Tariff = {
  effective_from: "2027-01-01",
  effective_until: "2027-04-01",
  rates: [
    rate({
      unit: "token",
      cache: {
        read: "0",
        write: "1",
        storage: "2",
        explicit: { read: "0", write: "1" },
      },
    }),
    rate({
      modality: "image",
      unit: "image",
      quantity: 1,
      minimum: "2",
      require_match: true,
      source: site + "/images",
      cache: { write: { "5m": "3" } },
      multipliers: [{ when: regional, factor: "1.1" }],
    }),
    rate({ modality: "audio", unit: "minute", quantity: 1, minimum: "15" }),
    rate({ modality: "video", unit: "hour", quantity: 1, minimum: "30" }),
  ],
  multipliers: [{ when: { batch: { equals: true } }, factor: { text: "0.5" } }],
};

function render(content: ReactNode) {
  return renderToStaticMarkup(
    <QueryClientProvider client={new QueryClient()}>
      {content}
    </QueryClientProvider>,
  );
}

void test("policy links stay on the current site when docs use a custom base path", () => {
  const docs = site + "/guides/catalog/";
  const limits = docs + "self-hosting/#limit-api-requests";
  assert.deepEqual(policyLinks(docs, "docs"), {
    terms: docs + "legal/terms/",
    privacy: docs + "legal/privacy/",
    cookies: docs + "legal/cookies/",
    limits,
  });
  assert.deepEqual(policyLinks(docs, "catalog"), {
    terms: "/legal/terms",
    privacy: "/legal/privacy",
    cookies: "/legal/cookies",
    limits,
  });
});

void test("list the effective dates, active rates, minima and explicit cache terms", () => {
  const row = model({
    tariff,
    applied_rules: [peak, regional],
    discount: "0.2",
    cache_block_tokens: 128,
  });
  const summary = render(<RateNotes model={row} compact />);
  for (const note of [
    "Peak hours · Weekends · 10:00–12:00 UTC",
    "Current rates · US region",
    "20% discount included",
    "Effective from 2027-01-01",
    "Ends before 2027-04-01",
    "Explicit cache blocks of 128 tokens",
    "Explicit cache uses the same read and write rates.",
    "Image minimum 2 images",
    "Audio minimum 15 seconds",
    "Video minimum 30 seconds",
  ])
    assert.ok(summary.includes(note), note);
  const page = render(<RateNotes model={row} compact={false} />);
  assert.doesNotMatch(page, /Peak hours/);
  const different = model({
    tariff: {
      rates: [rate({ cache: { explicit: { write: { "5m": "3" } } } })],
    },
  });
  assert.match(
    render(<RateNotes model={different} compact />),
    /Explicit cache · cache write 5m \$3.00/,
  );
  assert.match(
    render(<ModelPricing model={row} compact={false} />),
    /Cache write · 5m/,
  );
});

function regionalListing(): Offering {
  return model({
    tariff,
    summary: "Low latency inference",
    price_source: provider.url,
    applied_rules: [regional],
    comparison_basis: { input: "1", output: "2" },
    comparisons: [
      {
        source: site + "/other",
        input: "1.5",
        output: "3",
        differences: ["input", "output"],
      },
      { source: site + "/same", input: "1", output: "2", differences: [] },
    ],
    routes: [
      { id: "us", source: site + "/us", tariff },
      { id: "eu", source: site + "/eu" },
    ],
  });
}

void test("separate stale primary prices, fallback attribution and missing routes", () => {
  const row = regionalListing();
  const html = render(<PriceSources model={row} sources={[stale]} api={api} />);
  for (const text of [
    "Stale prices from Example",
    "Published rate",
    "before scheduled changes",
    "Another source",
    "Different input, output rates",
    "2 routes",
    "No published prices",
    "Effective from 2027-01-01",
  ])
    assert.ok(html.includes(text), text);
  const plan = model({ access: "oauth_plan" });
  assert.equal(
    render(<PriceSources model={plan} sources={[]} api={api} />),
    "",
  );
  const only = model({ routes: [{ id: "eu", source: site + "/eu" }] });
  assert.match(
    render(<PriceSources model={only} sources={[]} api={api} />),
    /1 route</,
  );
  const form = render(<WorkloadEditor models={[row, only]} api={api} />);
  assert.match(form, /Pro route/);
  assert.match(form, /Default/);
  assert.match(form, /Select a route/);
});

void test("Markdown reports time limits, comparison prices, routes and nested rates", () => {
  const text = modelText(site, regionalListing());
  for (const part of [
    "Low latency inference",
    "Effective from 2027-01-01",
    "Effective until 2027-04-01 (exclusive)",
    "Minimum billable quantity 15 seconds",
    "Minimum billable quantity 30 seconds",
    "Minimum billable quantity 2 images",
    "[Rate source](https://example.org/images)",
    "×1.1",
    "Text ×0.5",
    "Current prices include",
    "Standard rates before scheduled changes",
    "Different input, output",
    "Same base prices",
    "[Route eu]",
    "Price unknown",
  ])
    assert.ok(text.includes(part), part);
  assert.doesNotMatch(
    modelText(site, model({ access: "oauth_plan" })),
    /Observed changes/,
  );
  assert.doesNotMatch(
    modelText(site, regionalListing(), "##"),
    /Standard price comparison/,
  );
});

void test("the model header uses a provider summary and links only to secure references", () => {
  const row = model({
    summary: "A concise description",
    capabilities: { vision: true },
    parameters: { temperature: true },
  });
  const metadata = {
    id: "lab/pro",
    name: "Pro",
    links: [{ url: site + "/guide", label: "Guide" }, { url: "data:,invalid" }],
  };
  const html = render(
    <ModelArticle
      model={row}
      sources={[stale]}
      apiOrigin={api}
      sidebar={
        <Specifications model={row} metadata={metadata} sources={[stale]} />
      }
    />,
  );
  assert.match(html, /A concise description/);
  assert.match(html, /Stale · /);
  assert.ok(html.includes(`href="${site}/guide"`));
  assert.doesNotMatch(html, /data:,invalid/);
  assert.match(render(<ModelSupport model={row} preview />), /<h3>Parameters/);
  assert.match(render(<ModelSupport model={row} />), /<h2>Capabilities/);
  assert.equal(render(<ModelSupport model={model()} />), "");
});

void test("model resources separate weight variants from readable publishing links", () => {
  const metadata = {
    id: "lab/pro",
    name: "Pro",
    weights: [
      {
        url: site + "/first",
        label: "Hugging Face (NVFP4)",
        quantization: "nvfp4",
      },
      { url: site + "/second", label: "Hugging Face", quantization: "mxfp8" },
    ],
    links: [
      { url: site + "/card", type: "model_card" },
      { url: site + "/news", type: "announcement" },
      { url: site + "/notes", label: "Release notes", type: "blog" },
    ],
  };
  const markup = render(
    <Specifications model={model()} metadata={metadata} sources={[]} />,
  );
  assert.match(markup, /<dt>Hugging Face<\/dt>/);
  assert.match(markup, /<dt>Resources<\/dt>/);
  assert.match(markup, />NVFP4</);
  assert.match(markup, />MXFP8</);
  assert.match(markup, />Model card</);
  assert.match(markup, />Announcement</);
  assert.match(markup, />Release notes</);
  assert.doesNotMatch(markup, /model_card|nvfp4|mxfp8/);
});

void test("the rate expander counts only the rows beyond the initial six", () => {
  for (const size of [7, 8]) {
    const row = model({
      tariff: {
        rates: [
          rate({
            overrides: Array.from({ length: size }, (_, i) => ({
              when: { resolution: { equals: String(i) + "p" } },
              price: String(i),
            })),
          }),
        ],
      },
    });
    const html = render(<PricingConditions model={row} />);
    assert.ok(
      html.includes(size === 7 ? "Show 1 more rate<" : "Show 2 more rates<"),
    );
  }
});

void test("before a first observation the feed distinguishes loading and empty states", () => {
  const initial: ChangePage = {
    items: [],
    providers: [],
    has_more: false,
    first_observed_at: null,
    last_price_change: null,
    latest_id: 0,
  };
  assert.match(render(<Changes api={api} />), /Loading changes/);
  assert.match(
    render(<Changes api={api} initial={initial} />),
    /No changes observed since the first refresh/,
  );
  assert.equal(timestamp("unavailable"), "unavailable");
});

void test("activity keeps deleted prices distinct from withdrawn listings", () => {
  const item: Change = {
    id: 1,
    provider: "example",
    upstream_id: "lab/pro",
    name: "lab/pro",
    observed_at: "2027-01-01T00:00:00Z",
    kinds: ["price", "lifecycle"],
    details: [
      { label: "Input", kind: "price", unit: "per token", before: "$1.00" },
      { label: "Notice", kind: "lifecycle", before: "Available" },
      { label: "Output", kind: "price", after: "$4.00", unit: "per token" },
    ],
  };
  const html = render(<Activity items={[item]} />);
  for (const text of [
    "<code>example</code>",
    "Unpriced",
    "Not listed",
    "Show 1 more",
    "per token",
  ])
    assert.ok(html.includes(text), text);
  const named = render(<Activity items={[{ ...item, name: "Pro" }]} />);
  assert.ok(named.includes("<code>example/lab/pro</code>"));
});

void test("search allowances stay attached to the corresponding billing period", () => {
  const row = model({
    tariff: {
      rates: [
        rate({
          modality: "web_search",
          direction: "request",
          unit: "search",
          quantity: 1000,
          included_monthly: 1500,
        }),
        rate({
          modality: "maps_search",
          direction: "request",
          unit: "grounded_prompt",
          quantity: 1000,
          included_daily: 250,
        }),
      ],
    },
  });
  const html = render(<ModelPricing model={row} compact />);
  assert.match(html, /1,500 per month \(shared\)/);
  assert.match(html, /250 per day/);
  const markdown = modelText(site, row);
  assert.match(markdown, /Shared monthly allowance 1500/);
  assert.match(markdown, /Daily allowance 250/);
  assert.doesNotMatch(markdown, /Effective from|Standard rates before/);
});

void test("a directory description preserves a provider's exact withdrawal time", () => {
  const description = "Text and images";
  const row = model({
    status: "retired",
    summary: "The provider disabled this route on Jan 2, 2027 at 16:00 UTC.",
    notice_source: provider.url,
    details: {
      description,
      input_formats: ["text"],
      output_formats: ["text"],
      protocols: { chat: { base_url: site, sdk: {} } },
      recommended_api: "chat",
    },
  });
  const html = render(
    <ModelArticle model={row} sources={[provider]} description={description} />,
  );
  for (const content of [html, modelText(site, row)]) {
    assert.match(content, /Text and images/);
    assert.equal(content.split("16:00 UTC").length, 2);
  }
});

void test("render documented tiers, request metadata and per-duration cache fees", () => {
  const row = model({
    details: {
      description: "Text and images",
      input_formats: ["text"],
      output_formats: ["text"],
      protocols: { chat: { base_url: site, sdk: {} } },
      recommended_api: "chat",
      cache: { minimum: 1024, policy: "explicit", modes: [true, "fast"] },
      file_limits: { image: { count: 10 } },
    },
    prices: {
      input: "1",
      output: "3",
      tiers: [
        { above_tokens: 1000, input: "2", output: "4" },
        { above_tokens: 2000, input: "3", output: "5" },
      ],
    },
    tariff: {
      rates: [
        rate({
          unit: "token",
          cache: { write: { "5m": "1.25" } },
          overrides: [
            {
              when: { service_tier: { equals: "fast" } },
              price: "3",
              cache: { read: "0.2", write: "2" },
            },
            {
              when: { context: { gt: 1000 } },
              price: "2",
              replace_cache: true,
              cache: { write: { "5m": "2.50" } },
            },
            {
              when: { context: { gt: 2000 } },
              price: "3",
              cache: { write: { "5m": "3.75" } },
            },
          ],
        }),
        rate({
          modality: "audio",
          direction: "output",
          reasoning: "0",
          cache: { read: "0.05" },
          overrides: [{ when: regional, cache: { write: "2" } }],
        }),
      ],
    },
  });
  const html = render(
    <ModelArticle
      model={row}
      sources={[provider]}
      apiOrigin={api}
      sidebar={<Specifications model={row} sources={[provider]} />}
    />,
  );
  for (const part of [
    "Text and images",
    "Recommended API",
    "Example cost for 1,000 input",
  ])
    assert.ok(modelText(site, row).includes(part), part);
  for (const part of [
    "Pricing conditions",
    "Cache write · 5m",
    "$2.50",
    "$3.75",
    "Reasoning",
    "$0.00",
    "Minimum · 1024",
    "Policy · explicit",
    "true, fast",
  ])
    assert.ok(html.includes(part), part);
  const preview = render(
    <ModelArticle model={row} sources={[provider]} close={() => {}} />,
  );
  assert.doesNotMatch(preview, /Pricing conditions/);
  assert.doesNotMatch(
    modelText(site, row, "##"),
    /Recommended API|Text and images/,
  );
});

void test("only a billable selection exposes the comparison calculator", () => {
  const plan = model({
    access: "oauth_plan",
    prices: { input: "0", output: "0" },
  });
  const priced = model({ prices: { input: "0", output: "1" } });
  assert.equal(render(<CostCalculator models={[plan, model()]} />), "");
  assert.match(
    render(<CostCalculator models={[plan, priced]} />),
    /Estimate cost/,
  );
  assert.match(
    render(<CostCalculator models={[model({ has_rates: true })]} />),
    /Estimate cost/,
  );
});

void test("an incomplete change keeps its model link and cannot break other updates", () => {
  const event: Change = {
    id: 1,
    provider: "openrouter",
    upstream_id: "lab/embedding",
    name: "Embedding",
    observed_at: "2027-01-01T00:00:00Z",
    kinds: [],
    details: [],
  };
  const row = render(
    <Activity
      items={[event, { ...event, id: 2, kinds: ["price"], name: "Other" }]}
    />,
  );
  assert.match(row, /openrouter\/lab\/embedding/);
  assert.match(row, /Update/);
  assert.doesNotMatch(row, /tag-undefined/);
  assert.match(row, /Pricing/);
  const tagged = render(
    <Activity
      items={[
        {
          ...event,
          details: [
            { label: "Output", kind: "capabilities", after: "embedding" },
          ],
        },
      ]}
    />,
  );
  assert.match(tagged, /Capabilities/);
});

void test("show actual comparison amounts and their publication date", () => {
  const source = {
    ...provider,
    url: site + "/check",
    name: "Check",
    published_on: "2027-01-02",
  };
  const second = { ...source, url: site + "/secondary", name: "Secondary" };
  const row = model({
    price_source: provider.url,
    prices: { input: "1", output: "2" },
    comparisons: [
      { source: second.url, input: "1", output: "5", differences: ["output"] },
      {
        source: source.url,
        input: "1",
        output: "5",
        differences: ["output"],
      },
    ],
  });
  const html = render(
    <PriceSources model={row} sources={[provider, source, second]} api={api} />,
  );
  assert.match(
    html,
    /Published <time dateTime="2027-01-02">2027-01-02<\/time>/i,
  );
  for (const expected of ["$1.00", "$2.00", "$5.00"]) {
    assert.ok(html.includes(expected), expected);
  }
  const text = modelText(site, row);
  assert.match(text, /Different output/);
  assert.match(text, /Output \$5/);
  assert.doesNotMatch(html, /Differs|Matches/);
  assert.equal(html.match(/Different output rate/g)?.length, 1);
  assert.match(html, /Compared with Example/);
  assert.match(html, /Secondary and Check/);
  assert.doesNotMatch(text, /undefined|\$null/);
});

void test("show the price deadline, missing charges and retained notice in model views", () => {
  const row = model({
    notice_source: site + "/notice",
    notice_retained: true,
    retirement: "2027-01-09",
    pricing_status: "partial",
    missing_components: ["text_input", "text_output"],
    priced_components: ["image_input"],
    tariff: { rates: [rate({ modality: "image" })] },
    current_rates: [rate({ modality: "image" })],
    valid_until: "2027-01-04T01:00:00Z",
  });
  const html = render(
    <ModelArticle model={row} sources={[provider]} apiOrigin={api} />,
  );
  assert.match(html, /Earlier notice/);
  assert.match(html, /Missing rates · Text input, text output/);
  assert.match(html, /Recheck prices by/);
  assert.match(html, /01:00 UTC/);
  const text = modelText(site, row);
  assert.match(text, /2027-01-04T01:00:00Z/);
  assert.match(text, /Missing rates · Text input, text output/);
  assert.match(text, /Earlier notice/);
});

void test("discovery is a catalog event even for a deprecated provider listing", () => {
  const row = render(
    <Activity
      items={[
        {
          id: 6,
          provider: "mistral",
          upstream_id: "mistral-medium-3-5",
          name: "Medium",
          observed_at: "2026-12-31T00:00:00Z",
          kinds: ["listed"],
          details: [{ kind: "listed", label: "Status", after: "Deprecated" }],
        },
      ]}
    />,
  );
  assert.match(row, /First seen/);
  assert.match(row, /Deprecated/);
  assert.doesNotMatch(row, /New model/);
});

void test("flat request charges use the published unit and a single label", () => {
  const image = model({
    tariff: {
      rates: [
        rate({
          modality: "image",
          direction: "request",
          unit: "image",
          quantity: 1,
        }),
      ],
    },
  });
  assert.match(
    render(<RateCell model={image} direction="output" />),
    /Image \/ image/,
  );
  const row = model({
    tariff: {
      rates: [
        rate({
          modality: "request",
          direction: "request",
          unit: "request",
          quantity: 1,
          price: "0.05",
        }),
      ],
    },
  });
  assert.match(describe(row), /\$0\.05 per request in USD/);
  assert.match(modelText(site, row), /Request · \$0\.05 per request/);
  for (const result of [
    render(<RateCell model={row} direction="output" />),
    render(<ModelPricing model={row} compact={false} />),
  ]) {
    assert.match(result, /Request/);
    assert.doesNotMatch(result, /Request request/);
  }
});

void test("routing explains why the final charge is variable in HTML and Markdown", () => {
  const row = model({ pricing_status: "variable", has_rates: false });
  assert.match(render(<RateCell model={row} direction="input" />), /Variable/);
  assert.equal(render(<RateCell model={row} direction="output" />), "");
  for (const content of [
    render(<ModelPricing model={row} compact={false} />),
    modelText(site, row),
  ]) {
    assert.match(content, /Pricing depends on which models handle the request/);
    assert.doesNotMatch(content, /Price unknown|No verified rate/);
  }
});

void test("a price comparison source is counted once and identifies its additional charges", () => {
  const directory = {
    ...provider,
    name: "Directory",
    url: site + "/directory",
  };
  const row = model({
    price_source: provider.url,
    prices: { input: "8", output: "40" },
    comparisons: [
      { source: directory.url, input: "8", output: "40", differences: [] },
    ],
    tariff: {
      rates: [
        rate({
          modality: "web_search",
          direction: "request",
          quantity: 1000,
          unit: "search",
          price: "10",
          source: directory.url,
        }),
        rate({ modality: "audio", price: "8", source: directory.url }),
      ],
    },
  });
  const markup = render(
    <PriceSources model={row} sources={[provider, directory]} api={api} />,
  );
  assert.match(markup, /2 sources/);
  assert.equal(markup.split('href="' + directory.url + '"').length, 2);
  assert.match(markup, /Web search · \$10\.00 per 1,000 searches/);
  assert.match(markup, /Audio input · \$8\.00 per 1M tokens/);
  assert.doesNotMatch(markup, /Additional charges/);
  const noComparison = render(
    <PriceSources
      model={{ ...row, comparisons: [] }}
      sources={[provider, directory]}
      api={api}
    />,
  );
  assert.match(noComparison, /2 sources/);
  assert.match(noComparison, /Audio input · \$8\.00 per 1M tokens/);
});

void test("provider artwork resolves only files that ship in this build", () => {
  const alias = render(<ProviderIcon id="custom" iconKey="fireworks-ai" />);
  assert.match(alias, /src="\/logos\/fireworks-ai.svg"/);
  for (const id of ["assemblyai", "deepgram", "cartesia", "openai"]) {
    for (const iconKey of [
      undefined,
      "missing-mark",
      "https://other.example/icon",
    ]) {
      const markup = render(<ProviderIcon id={id} iconKey={iconKey} />);
      assert.ok(markup.includes('src="/logos/' + id + '.svg"'), markup);
    }
  }
  for (const id of ["custom", "../unknown", "constructor", "assembly"]) {
    const markup = render(<ProviderIcon id={id} />);
    assert.doesNotMatch(markup, /<img/);
    assert.match(markup, /aria-hidden="true"/);
  }
});

void test("capabilities without dedicated artwork keep a decorative icon", () => {
  const markup = render(<CapabilityIcon name="citations" />);
  assert.match(markup, /lucide-puzzle/);
  assert.match(markup, /aria-hidden="true"/);
  assert.notEqual(markup, render(<CapabilityIcon name="vision" />));
});

void test("the first output megapixel and later megapixels have distinct rates everywhere", () => {
  const row = model({
    model_type: "image",
    has_rates: true,
    tariff: {
      rates: [
        rate({
          modality: "image",
          direction: "output",
          unit: "megapixel",
          price: "0.015",
          quantity: 1,
          minimum: "1",
          additional_unit_price: "0.002",
        }),
      ],
    },
  });
  const table = render(<ModelPricing model={row} compact={false} />);
  assert.match(table, /First output MP/);
  assert.match(table, /Additional output MP/);
  assert.match(
    render(<RateNotes model={row} compact={false} />),
    /Minimum 1 output megapixel per request/,
  );
  const cell = render(<RateCell model={row} direction="output" />);
  for (const value of [cell, describe(row), modelText(site, row)]) {
    assert.match(value, /first (?:output )?megapixel/i);
    assert.match(value, /additional (?:output )?megapixel/i);
    assert.match(value, /\$0\.015/);
    assert.match(value, /\$0\.002/);
  }
});
