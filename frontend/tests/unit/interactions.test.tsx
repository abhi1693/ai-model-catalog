import "./dom";
import assert from "node:assert/strict";
import test, { afterEach } from "node:test";
import { renderToString } from "react-dom/server";
import { Disclosure } from "../../src/ui/molecules/disclosure";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import {
  type ChangePage,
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

void test("history for a new listing distinguishes missing observations from an unchanged price", async () => {
  const client = queries();
  client.setQueryData(
    getListChangesQueryKey({
      ...identity,
      kind: "price",
      compact: true,
      limit: 5,
    }),
    empty,
  );
  render(
    <QueryClientProvider client={client}>
      <PriceSources model={model()} sources={[provider]} api={api} />
    </QueryClientProvider>,
  );
  fireEvent.click(screen.getByRole("button", { name: "Price history" }));
  assert.ok(await screen.findByText("No verified observations yet."));
  assert.equal(screen.queryByText("No price changes observed."), null);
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
