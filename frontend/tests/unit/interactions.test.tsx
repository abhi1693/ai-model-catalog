import "./dom";
import assert from "node:assert/strict";
import test, { afterEach } from "node:test";
import { renderToString } from "react-dom/server";
import { Disclosure } from "../../src/ui/molecules/disclosure";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import {
  type ChangeDetail,
  type ChangePage,
  type ChangeValue,
  type Estimate,
  getEstimateCostQueryKey,
  getListChangesQueryKey,
} from "../../src/api/catalog";
import { Changes } from "../../src/catalog/changes/changes";
import { WorkloadEditor } from "../../src/catalog/pricing/calculator";
import { PricingConditions } from "../../src/catalog/pricing/conditions";
import { PriceSources } from "../../src/catalog/pricing/evidence";
import { model, provider, rate } from "./models";

const api = "https://api.example.org";
const identity = { provider: "example", upstream_id: "lab/pro" };
const empty: ChangePage = {
  items: [],
  providers: [],
  has_more: false,
  latest_id: 0,
  first_observed_at: null,
  last_price_change: null,
};

function queries() {
  return new QueryClient({
    defaultOptions: {
      queries: { staleTime: Infinity, gcTime: Infinity, retry: false },
    },
  });
}
afterEach(cleanup);

void test("paginating then searching resets the cursor, restores focus and scopes the RSS link", () => {
  const client = queries();
  const first: ChangePage = {
    ...empty,
    items: [
      {
        ...identity,
        id: 8,
        name: "Pro",
        kinds: ["price"],
        observed_at: provider.checked_at,
        details: [{ kind: "price", label: "Input", before: "$3", after: "$2" }],
      },
    ],
    latest_id: 8,
    has_more: true,
  };
  const selection = {
    upstream_id: identity.upstream_id,
    since: provider.checked_at,
  };
  client.setQueryData(
    getListChangesQueryKey({ ...selection, compact: true }),
    first,
  );
  client.setQueryData(
    getListChangesQueryKey({ ...selection, compact: true, before: 8 }),
    {
      ...first,
      has_more: false,
      items: [{ ...first.items[0], id: 7, name: identity.upstream_id }],
    } satisfies ChangePage,
  );
  client.setQueryData(
    getListChangesQueryKey({ ...selection, compact: true, q: "pro" }),
    first,
  );
  client.setQueryData(getListChangesQueryKey({ compact: true }), empty);
  render(
    <QueryClientProvider client={client}>
      <Changes api={api} selection={selection} />
    </QueryClientProvider>,
  );
  fireEvent.click(screen.getByRole("button", { name: "Older changes" }));
  assert.equal(
    document.activeElement,
    screen.getByRole("heading", { name: "Catalog changes" }),
  );
  assert.ok(screen.getByRole("button", { name: "Newer changes" }));
  assert.ok(screen.getByText(identity.upstream_id));
  assert.ok(screen.getByText(identity.provider));
  const search = screen.getByRole("searchbox");
  fireEvent.change(search, { target: { value: " pro " } });
  assert.equal(screen.queryByRole("button", { name: "Newer changes" }), null);
  const feed = screen.getByRole("link", { name: "RSS feed" });
  assert.equal(
    new URL(feed.getAttribute("href") ?? "").searchParams.get("q"),
    "pro",
  );
  assert.equal(new URLSearchParams(window.location.search).get("q"), "pro");
  fireEvent.click(screen.getByRole("button", { name: "Clear filters" }));
  assert.equal(window.location.search, "");
  assert.ok(screen.getByText("No changes observed since the first refresh."));
});

function openHistory(page: ChangePage) {
  const client = queries();
  client.setQueryData(
    getListChangesQueryKey({
      ...identity,
      kind: "price",
      compact: true,
      limit: 5,
    }),
    page,
  );
  render(
    <QueryClientProvider client={client}>
      <PriceSources model={model()} sources={[provider]} api={api} />
    </QueryClientProvider>,
  );
  fireEvent.click(screen.getByRole("button", { name: "Price history" }));
  return client;
}

void test("history for a new listing distinguishes missing observations from an unchanged price", async () => {
  openHistory(empty);
  assert.ok(await screen.findByText("No verified observations yet."));
  assert.equal(screen.queryByText("No price changes observed."), null);
});

function observation(details: ChangeDetail[]): ChangePage {
  return {
    ...empty,
    latest_id: 8,
    first_observed_at: "2027-01-01T07:56:00Z",
    last_price_change: "2027-01-01T15:56:00Z",
    items: [
      {
        ...identity,
        id: 8,
        name: "Pro",
        kinds: [...new Set(details.map((d) => d.kind))],
        observed_at: "2027-01-01T15:56:00Z",
        details,
      },
    ],
  };
}

const tokens = {
  kind: "price",
  unit: "per 1M tokens",
} satisfies Partial<ChangeDetail>;

void test("history compares all three prices together and keeps unrelated changes separate", async () => {
  openHistory(
    observation([
      { ...tokens, label: "Input", before: "$1.80", after: "$1.40" },
      { ...tokens, label: "Cache read", before: "$0.45", after: "$0.25998" },
      { ...tokens, label: "Output", before: "$5.75", after: "$4.40" },
      {
        kind: "limits",
        label: "Context window",
        before: "1,048,576",
        after: "262,144",
      },
      {
        kind: "capabilities",
        label: "Vision",
        before: "Unsupported",
        after: "Supported",
      },
      {
        kind: "evidence",
        label: "Models.dev comparison",
        after: "Different input $1.80",
      },
    ]),
  );
  const table = await screen.findByRole("table", { name: /USD per 1M tokens/ });
  assert.deepEqual(
    [...table.querySelectorAll("tbody tr")].map((row) =>
      [...row.children].map((cell) => cell.textContent),
    ),
    [
      ["Input", "$1.80", "$1.40", "−22.2%"],
      ["Cache read", "$0.45", "$0.25998", "−42.2%"],
      ["Output", "$5.75", "$4.40", "−23.5%"],
    ],
  );
  const observed = screen.getAllByText(/15:56 UTC/);
  assert.equal(observed.length, 1);
  assert.equal(observed[0].closest("time")?.dateTime, "2027-01-01T15:56:00Z");
  assert.ok(screen.getByText(/07:56 UTC/));
  const toggle = screen.getByRole("button", {
    name: "3 other changes",
    expanded: false,
  });
  assert.ok(!table.textContent.includes("Vision"));
  fireEvent.click(toggle);
  assert.ok(screen.getByText("Context window"));
  assert.ok(screen.getByText("Supported"));
  assert.ok(screen.getByText("Different input $1.80"));
  fireEvent.click(toggle);
  assert.equal(toggle.getAttribute("aria-expanded"), "false");
});

void test("history distinguishes missing prices, zeroes, small changes and pricing rules", async () => {
  openHistory(
    observation([
      { ...tokens, label: "Input", before: "$0.00", after: "$0.15" },
      { ...tokens, label: "Output", before: "$0.01", after: "$0.00" },
      { ...tokens, label: "Cache read", before: "$0.25" },
      { ...tokens, label: "Cache write", after: "$0.00" },
      {
        ...tokens,
        label: "Audio input",
        before: "$0.00000001",
        after: "$0.000000012",
      },
      { ...tokens, label: "Image input", before: "$1.00", after: "$0.99999" },
      {
        kind: "price",
        unit: "per image",
        label: "Image output",
        after: "$0.12",
      },
      {
        kind: "price",
        label: "Priority multiplier",
        before: "2×",
        after: "3×",
      },
      { kind: "price", label: "Batch multiplier", before: "0.5×" },
      { kind: "price", label: "Sample route", after: "Updated" },
    ]),
  );
  await screen.findByRole("table", { name: /USD per 1M tokens/ });
  for (const name of [
    "From $0",
    "−100%",
    "Removed",
    "Added",
    "+20%",
    "Down <0.1%",
  ]) {
    assert.ok(screen.getByRole("cell", { name }));
  }
  assert.equal(screen.getAllByText("Unpriced").length, 2);
  assert.equal(screen.getAllByRole("table").length, 1);
  fireEvent.click(screen.getByRole("button", { name: "Show 4 more rates" }));
  assert.ok(screen.getByRole("table", { name: /USD per image/ }));
  assert.ok(screen.getByText("3×"));
  assert.ok(screen.getByText("Not listed"));
  assert.ok(screen.getByText("Updated"));
  fireEvent.click(screen.getByRole("button", { name: "Show fewer rates" }));
  assert.equal(screen.getAllByRole("table").length, 1);
});

void test("history does not invent a movement for nonnumeric or equivalent prices", async () => {
  openHistory(
    observation([
      { ...tokens, label: "Input", before: "$1.00", after: "$1" },
      {
        ...tokens,
        label: "Output",
        before: "Contact provider",
        after: "$1.50",
      },
      { ...tokens, label: "Audio", before: "$0.20", after: "Included" },
      { ...tokens, label: "Image", before: "$0.01", after: "$0.010001" },
      { ...tokens, label: "Video", before: "$0.10", after: "$1" },
      { ...tokens, label: "Cache read", before: "$0.50", after: "$0.125" },
      {
        ...tokens,
        label: "Storage",
        unit: "per 1M token-hours",
        after: "$1.00",
      },
      {
        ...tokens,
        kind: "schedule",
        label: "Off-peak",
        before: "$1.00",
        after: "$0.50",
      },
    ]),
  );
  await screen.findByRole("table", { name: /USD per 1M tokens/ });
  assert.equal(screen.getAllByRole("cell", { name: "—" }).length, 3);
  assert.ok(screen.getByRole("cell", { name: "Up <0.1%" }));
  assert.ok(screen.getByRole("cell", { name: "+900%" }));
  fireEvent.click(screen.getByRole("button", { name: "Show 1 more rate" }));
  assert.ok(screen.getByRole("table", { name: /USD per 1M token-hours/ }));
  fireEvent.click(screen.getByRole("button", { name: "1 other change" }));
  assert.ok(
    screen
      .getByText("Off-peak")
      .parentElement?.textContent.includes("per 1M tokens"),
  );
});

void test("moving through history returns focus to the panel and identifies the latest change", async () => {
  const first = observation([
    { ...tokens, label: "Input", before: "$2", after: "$1" },
  ]);
  const client = openHistory({ ...first, has_more: true });
  const earlier = {
    ...first,
    items: [
      {
        ...first.items[0],
        id: 7,
        observed_at: "2027-01-01T11:00:00Z",
        details: [{ ...tokens, label: "Input", before: "$4", after: "$2" }],
      },
    ],
  } satisfies ChangePage;
  client.setQueryData(
    getListChangesQueryKey({
      ...identity,
      kind: "price",
      compact: true,
      limit: 5,
      before: 8,
    }),
    earlier,
  );
  const older = await screen.findByRole("button", { name: "Older changes" });
  fireEvent.click(older);
  assert.ok(
    document.activeElement ===
      screen.getByRole("region", { name: "Price history" }),
  );
  assert.ok(screen.getByText("11:00 UTC"));
  assert.ok(screen.getByText(/Latest change/));
  fireEvent.click(screen.getByRole("button", { name: "Newer changes" }));
  assert.ok(screen.getByText("Latest"));
});

void test("history keeps each route's charges together, including added and removed routes", async () => {
  const input = { label: "Input", unit: "per 1M tokens" } satisfies ChangeValue;
  openHistory(
    observation([
      {
        kind: "price",
        label: "New route",
        after: "Added",
        route_changes: [
          { ...input, after: "$0.345" },
          { ...input, label: "Output", after: "$16.58" },
        ],
      },
      {
        kind: "price",
        label: "Old route",
        after: "Removed",
        route_changes: [{ ...input, before: "$0.00" }],
      },
      {
        kind: "price",
        label: "Cloud route",
        after: "Updated",
        route_changes: [
          { ...input, before: "$3", after: "$1.50" },
          { label: "Max output", before: "8,192", after: "16,384" },
        ],
      },
      { kind: "limits", label: "Context window", after: "100,000" },
    ]),
  );
  const added = await screen.findByRole("group", { name: "New route" });
  assert.ok(added.textContent.includes("$0.345"));
  assert.ok(added.textContent.includes("$16.58"));
  assert.ok(!added.textContent.includes("Unpriced"));
  assert.ok(
    screen
      .getByRole("group", { name: "Old route" })
      .textContent.includes("$0.00"),
  );
  const cloud = screen.getByRole("group", { name: "Cloud route" });
  assert.ok(cloud.textContent.includes("−50%"));
  assert.ok(cloud.textContent.includes("16,384"));
  assert.ok(screen.getByRole("button", { name: "1 other change" }));
});

void test("a routed estimate keeps a negative answer distinct from a cleared choice", () => {
  const client = queries();
  const result: Estimate = {
    ...identity,
    total: "0.4",
    subtotal: "0.4",
    applied: [],
    at: provider.checked_at,
    sources: [provider],
    warnings: [],
    lines: [
      {
        component: "video_seconds",
        price: "0.2",
        quantity: 1,
        unit: "second",
        units: "2",
        cost: "0.4",
        source: provider.url,
      },
    ],
  };
  const row = model({
    routes: [
      {
        id: "standard",
        source: provider.url,
        tariff: {
          rates: [
            rate({
              modality: "video",
              direction: "output",
              unit: "second",
              quantity: 1,
              price: "0.2",
              overrides: [
                { when: { generate_audio: { equals: true } }, price: "0.3" },
              ],
            }),
          ],
        },
      },
    ],
  });
  client.setQueryData(
    getEstimateCostQueryKey({
      ...identity,
      route: "standard",
      video_seconds: 2,
      requests: 1,
      generate_audio: false,
    }),
    result,
  );
  render(
    <QueryClientProvider client={client}>
      <WorkloadEditor models={[row]} />
    </QueryClientProvider>,
  );
  fireEvent.change(screen.getByRole("combobox", { name: "Route" }), {
    target: { value: "standard" },
  });
  const audio = screen.getByRole("combobox", { name: "Generate audio" });
  fireEvent.change(audio, { target: { value: "false" } });
  fireEvent.change(screen.getByRole("spinbutton", { name: "Video seconds" }), {
    target: { value: "2" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Calculate" }));
  assert.ok(screen.getByText("$0.40 USD"));
  assert.ok(screen.getByText("2 × $0.20 / 1 second"));
  assert.ok(!screen.queryByText(/Count cached/));
  fireEvent.change(audio, { target: { value: "" } });
  assert.equal(screen.queryByRole("region", { name: "Cost breakdown" }), null);
  assert.ok(screen.getByRole("option", { name: "Choose", selected: true }));
});

void test("expand and collapse a schedule with more than six variants", () => {
  const overrides = Array.from({ length: 7 }, (_, i) => ({
    when: { resolution: { equals: (i + 1) * 100 + "p" } },
    price: String(i + 1),
  }));
  render(
    <PricingConditions
      model={model({ tariff: { rates: [rate({ overrides })] } })}
    />,
  );
  assert.equal(screen.getAllByRole("rowheader").length, 6);
  fireEvent.click(screen.getByRole("button", { name: "Show 1 more rate" }));
  assert.equal(screen.getAllByRole("rowheader").length, 7);
  fireEvent.click(screen.getByRole("button", { name: "Show fewer rates" }));
  assert.equal(screen.getAllByRole("rowheader").length, 6);
});

void test("a price panel opened before hydration stays open and interactive", (context) => {
  const warnings = context.mock.method(console, "error", () => {});
  const panel = (
    <Disclosure group="prices" title="Estimate cost">
      {(open) => (open ? "Enter usage" : "Closed")}
    </Disclosure>
  );
  const container = document.createElement("div");
  document.body.append(container);
  container.innerHTML = renderToString(panel);
  const native = container.querySelector("details");
  assert.ok(native);
  native.open = true;
  render(panel, { container, hydrate: true });
  const toggle = screen.getByRole("button", {
    name: "Estimate cost",
    expanded: true,
  });
  assert.ok(native.open && screen.getByText("Enter usage"));
  native.open = false;
  fireEvent(native, new window.Event("toggle"));
  assert.equal(toggle.getAttribute("aria-expanded"), "false");
  assert.equal(warnings.mock.callCount(), 0);
});
