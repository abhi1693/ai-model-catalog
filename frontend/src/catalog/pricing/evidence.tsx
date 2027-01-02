"use client";

import { useId } from "react";
import { useSearchParams } from "next/navigation";
import { cursor, type Cursor } from "../page-options";
import { usePageOptions } from "../use-page-options";
import {
  AlertTriangle,
  Calculator,
  Check,
  Clock3,
  ExternalLink,
  Layers,
  MapPin,
} from "lucide-react";
import {
  getGetChangesRssUrl,
  getListChangesUrl,
  type Offering,
  type PriceEvidence,
  type Rate,
  type Route,
  type Source,
} from "../../api/catalog";
import { Disclosure } from "../../ui/molecules/disclosure";
import { rateGroups } from "./condition-rows";
import { RateTable } from "./conditions";
import { rateFees } from "./rate-fees";
import { PriceHistory } from "./price-history";
import { timestamp } from "../changes/activity";
import {
  label,
  minimumUnit,
  missingRates,
  price,
  rateLabel,
  rateUnit,
  steppedPrice,
} from "../format";
import { ruleLabel, weeklySchedule } from "./condition-labels";
import { charges } from "../rules";
import { WorkloadEditor } from "./calculator";
import { OriginBadge, publisher } from "../source-origin";

function SourceLink({
  url,
  sources,
  provider,
  additional,
  reviewed,
}: {
  url: string;
  sources: Source[];
  provider: string;
  additional?: Rate[];
  reviewed?: boolean;
}) {
  const source = reviewed ? undefined : sources.find((s) => s.url === url);
  return (
    <div className="source-check">
      <div className="price-publisher">
        <a href={url} target="_blank" rel="noreferrer">
          {reviewed ? "Reviewed price" : (source?.name ?? "Published rate")}{" "}
          <ExternalLink size={12} aria-hidden />
        </a>
        <OriginBadge origin={publisher(source, provider)} />
      </div>
      {source?.stale && <strong>Stale</strong>}
      {source?.published_on && (
        <span className="publication">
          Published{" "}
          <time dateTime={source.published_on}>{source.published_on}</time>
        </span>
      )}
      {source?.checked_at && (
        <span>Checked {timestamp(source.checked_at, "split")}</span>
      )}
      {additional?.map((rate) => (
        <span
          className="source-charge"
          key={[rate.modality, rate.direction, rate.unit].join("/")}
        >
          {rate.direction === "request" && rate.modality !== "request"
            ? label(rate.modality)
            : rateLabel(rate)}{" "}
          · {steppedPrice(rate) ?? price(rate.price) + " per " + rateUnit(rate)}
        </span>
      ))}
    </div>
  );
}

export function RateNotes({
  model,
  compact,
}: {
  model: Offering;
  compact: boolean;
}) {
  const tariff = model.tariff;
  if (!tariff) return null;
  const rates = model.current_rates ?? tariff.rates;
  const input = rates.find(
    (r) => r.direction === "input" && r.modality === "text",
  );
  const missing = missingRates(model);
  const deadline = model.current_rates?.length && model.valid_until;
  const details = [
    ...(missing ? [missing] : []),
    ...(tariff.notes ?? []),
    ...(model.applied_rules ?? []).flatMap((r) => {
      const hours = weeklySchedule(r);
      if (hours) return compact ? ["Peak hours · " + hours] : [];
      const { title, detail } = ruleLabel(r);
      return ["Current rates · " + [title, detail].filter(Boolean).join(" · ")];
    }),
    ...(tariff.effective_from
      ? ["Effective from " + tariff.effective_from]
      : []),
    ...(tariff.effective_until
      ? ["Ends before " + tariff.effective_until]
      : []),
    ...(model.discount != null
      ? [
          (Number(model.discount) * 100).toLocaleString("en-US") +
            "% discount included",
        ]
      : []),
    ...(model.cache_block_tokens
      ? [
          "Explicit cache blocks of " +
            model.cache_block_tokens.toLocaleString("en-US") +
            " tokens",
        ]
      : []),
    ...(input?.cache?.storage != null
      ? ["Cache storage " + price(input.cache.storage) + " per 1M token-hours"]
      : []),
    ...(input?.cache?.explicit
      ? [
          input.cache.read != null &&
          input.cache.write != null &&
          input.cache.explicit.read === input.cache.read &&
          input.cache.explicit.write === input.cache.write &&
          input.cache.explicit.storage == null
            ? "Explicit cache uses the same read and write rates."
            : "Explicit cache · " + charges({ cache: input.cache.explicit }),
        ]
      : []),
    ...rates.flatMap((r) => [
      ...(r.minimum
        ? [
            r.unit === "megapixel"
              ? `Minimum ${r.minimum} ${r.direction} ${minimumUnit(r)} per request`
              : label(r.modality) +
                " minimum " +
                r.minimum +
                " " +
                minimumUnit(r),
          ]
        : []),
      ...(r.require_match
        ? ["Select a " + r.modality + " variant to confirm the rate"]
        : []),
    ]),
  ];
  if (!details.length && !deadline) return null;
  return (
    <div className="rate-notes">
      {!!deadline && <p>Recheck prices by {timestamp(deadline)}</p>}
      {[...new Set(details)].map((text) => (
        <p key={text}>{text}</p>
      ))}
    </div>
  );
}

type OfferingSources = { model: Offering; sources: Source[] };

type SourceRow = {
  url: string;
  comparison?: PriceEvidence;
  additional: Rate[];
};

function sourceRows(model: Offering) {
  const rows = new Map<string, SourceRow>();
  function row(url: string) {
    const entry: SourceRow = rows.get(url) ?? { url, additional: [] };
    rows.set(url, entry);
    return entry;
  }
  if (model.price_source) row(model.price_source);
  for (const comparison of model.comparisons ?? [])
    row(comparison.source).comparison = comparison;
  for (const rate of model.tariff?.rates ?? [])
    if (rate.source) row(rate.source).additional.push(rate);
  return [...rows.values()];
}

function Comparison({
  model,
  sources,
  rows,
}: OfferingSources & { rows: SourceRow[] }) {
  const url = model.price_source;
  const reference = sources.find((source) => source.url === url);
  const base = model.comparison_basis ?? model.prices;
  return (
    <div className="price-comparison">
      {base && url && model.comparisons?.length ? (
        <div className="pricing">
          <table aria-label="Price comparison">
            <caption>
              USD per 1M tokens · Standard rates
              {model.comparison_basis && " before scheduled changes"}
              {reference && " · Compared with " + reference.name}
            </caption>
            <thead>
              <tr>
                <th scope="col">Source</th>
                <th scope="col">Input</th>
                <th scope="col">Output</th>
                <th scope="col">Cache read</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((row) => {
                const amounts = row.url === url ? base : row.comparison;
                return (
                  <tr key={row.url}>
                    <th scope="row">
                      <SourceLink
                        {...row}
                        sources={sources}
                        provider={model.provider}
                        reviewed={!!model.price_review && row.url === url}
                      />
                    </th>
                    {(["input", "output", "cache_read"] as const).map((k) => {
                      const differs = row.comparison?.differences.includes(k);
                      return (
                        <td key={k} className={differs ? "price-conflict" : ""}>
                          {price(amounts?.[k])}
                          {differs && (
                            <AlertTriangle
                              size={13}
                              aria-label={"Different " + label(k)}
                            />
                          )}
                        </td>
                      );
                    })}
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      ) : (
        rows.map((row) => (
          <SourceLink
            key={row.url}
            {...row}
            sources={sources}
            provider={model.provider}
            reviewed={!!model.price_review && row.url === url}
          />
        ))
      )}
    </div>
  );
}

function conflictingSources(model: Offering, sources: Source[]) {
  const conflicts = new Map<string, string[]>();
  for (const row of model.comparisons ?? []) {
    if (!row.differences.length) continue;
    const name =
      sources.find((item) => item.url === row.source)?.name ?? "Another source";
    const fields = row.differences.join(", ").replaceAll("_", " ");
    const summary =
      "Different " + fields + (row.differences.length > 1 ? " rates" : " rate");
    conflicts.set(summary, [...(conflicts.get(summary) ?? []), name]);
  }
  return conflicts;
}

const names = new Intl.ListFormat("en");

function priceOptions(params: URLSearchParams) {
  const panel = params.get("panel") ?? "";
  return { panel, position: panel === "history" ? cursor(params) : {} };
}

function RouteRates({ route }: { route: Route }) {
  const rates = route.tariff?.rates;
  if (!rates?.length) return <div>No published prices</div>;
  const flat = rates.filter((rate) => !rate.overrides?.length);
  const groups = rateGroups(route, "route");
  return (
    <>
      {!!flat.length && (
        <dl className="route-rates">
          {flat.flatMap((rate) =>
            Array.from(rateFees(rate), ([field, amount]) => (
              <div
                key={[rate.modality, rate.direction, rate.unit, field].join(
                  "/",
                )}
              >
                <dt>{rateLabel(rate, field)}</dt>
                <dd>
                  <strong>{amount}</strong>
                  {field !== "Included" && " per " + rateUnit(rate)}
                </dd>
              </div>
            )),
          )}
        </dl>
      )}
      {!!groups.length && (
        <div className="conditions route-conditions">
          {groups.map((group, index) => (
            <RateTable
              key={group.name + group.unit}
              group={group}
              single={false}
              suffix={"_route_" + route.id + (index ? "_" + (index + 1) : "")}
            />
          ))}
        </div>
      )}
    </>
  );
}

export function PriceSources({
  model: m,
  sources,
  api,
}: OfferingSources & { api: string }) {
  const group = useId();
  const params = useSearchParams();
  const [{ panel, position }, setPanel] = usePageOptions(
    params ? priceOptions(params) : { panel: "", position: {} },
    priceOptions,
    (next) => {
      const query = new URLSearchParams();
      if (next.panel) query.set("panel", next.panel);
      const { before, after } = next.position;
      if (before) query.set("before", String(before));
      if (after) query.set("after", String(after));
      return "?" + query;
    },
    ["panel", "before", "after"],
  );
  function disclosure(name: string) {
    return {
      expanded: panel === name,
      onExpandedChange: (open: boolean) =>
        setPanel({ panel: open ? name : "", position: {} }, false, ["rates"]),
    };
  }
  function navigate(next: Cursor) {
    setPanel({ panel: "history", position: next }, false, ["rates"]);
  }
  if (m.access === "oauth_plan") return null;
  const rows = sourceRows(m);
  const count = rows.length;
  const primary = sources.find((s) => s.url === m.price_source);
  const conflicts = conflictingSources(m, sources);
  const filters = { provider: m.provider, upstream_id: m.upstream_id };
  return (
    <section className="price-evidence" aria-label="Price sources">
      <div className="price-actions">
        {(m.has_rates || m.prices) && (
          <Disclosure
            defer
            group={group}
            {...disclosure("estimate")}
            title={
              <>
                <Calculator size={15} aria-hidden />
                Estimate cost
              </>
            }
          >
            <div className="cost-calculator">
              <WorkloadEditor models={[m]} api={api} />
            </div>
          </Disclosure>
        )}
        {count > 0 && (
          <Disclosure
            group={group}
            {...disclosure("sources")}
            title={
              <>
                {conflicts.size ? (
                  <AlertTriangle
                    size={15}
                    className="price-conflict"
                    aria-hidden
                  />
                ) : m.comparisons?.length ? (
                  <Check size={15} className="price-verified" aria-hidden />
                ) : (
                  <Layers size={15} aria-hidden />
                )}
                {count} {count === 1 ? "source" : "sources"}
              </>
            }
          >
            <Comparison model={m} sources={sources} rows={rows} />
          </Disclosure>
        )}
        {!!m.routes?.length && (
          <Disclosure
            group={group}
            {...disclosure("routes")}
            title={
              <>
                <MapPin size={15} aria-hidden />
                {m.routes.length} {m.routes.length === 1 ? "route" : "routes"}
              </>
            }
          >
            <div className="route-prices">
              {m.routes?.map((r) => (
                <div key={r.id} role="group" aria-label={r.id}>
                  <div className="route-heading">
                    <strong>{r.id}</strong>
                    {r.tariff?.effective_from && (
                      <span>Effective from {r.tariff.effective_from}</span>
                    )}
                  </div>
                  <RouteRates route={r} />
                  <SourceLink
                    url={r.source}
                    sources={sources}
                    provider={m.provider}
                  />
                </div>
              ))}
            </div>
          </Disclosure>
        )}
        <Disclosure
          group={group}
          {...disclosure("history")}
          title={
            <>
              <Clock3 size={15} aria-hidden />
              Price history
            </>
          }
        >
          {(open) =>
            open ? (
              <PriceHistory
                filters={filters}
                api={api}
                cursor={position}
                navigate={navigate}
              />
            ) : (
              <div className="history-links">
                <a
                  href={api + getGetChangesRssUrl(filters)}
                  type="application/rss+xml"
                >
                  Model RSS feed
                </a>
                <a
                  href={
                    "/changes" +
                    new URL(
                      getListChangesUrl({ ...filters, kind: "price" }),
                      api,
                    ).search
                  }
                >
                  View price changes
                </a>
              </div>
            )
          }
        </Disclosure>
        {primary?.stale && (
          <div className="price-conflict">Stale prices from {primary.name}</div>
        )}
        {Array.from(conflicts, ([summary, group]) => (
          <div className="price-conflict" key={summary}>
            {names.format(group)} · {summary}
          </div>
        ))}
      </div>
    </section>
  );
}
