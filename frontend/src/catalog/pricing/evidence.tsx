"use client";

import { useId, useState } from "react";
import {
  AlertTriangle,
  Calculator,
  Check,
  Clock3,
  ExternalLink,
  Layers,
  MapPin,
  Rss,
} from "lucide-react";
import {
  getGetChangesRssUrl,
  getListChangesUrl,
  type Offering,
  type Source,
  useListChanges,
} from "../../api/catalog";
import { Disclosure } from "../../ui/molecules/disclosure";
import { Button } from "../../ui/atoms/button";
import { RetryMessage } from "../../ui/molecules/retry-message";
import { ChangeDetails, timestamp } from "../changes/activity";
import { label, missingRates, price } from "../format";
import { ruleLabel, weeklySchedule } from "./condition-labels";
import { charges } from "../rules";
import { WorkloadEditor } from "./calculator";

function History({ model, api }: { model: Offering; api: string }) {
  const [cursors, setCursors] = useState<number[]>([]);
  const filters = { provider: model.provider, upstream_id: model.upstream_id };
  const { data, isError, refetch } = useListChanges(
    {
      ...filters,
      kind: "price",
      compact: true,
      before: cursors.at(-1),
      limit: 5,
    },
    { query: { retry: false } },
  );
  return (
    <section className="price-history" aria-label="Price history">
      <a href={api + getGetChangesRssUrl(filters)} type="application/rss+xml">
        <Rss size={14} aria-hidden />
        Model RSS feed
      </a>
      {isError ? (
        <RetryMessage inline retry={() => void refetch()}>
          Could not load price history.
        </RetryMessage>
      ) : !data ? (
        <span role="status">Loading history…</span>
      ) : (
        <>
          {data.first_observed_at ? (
            <div>First observed {timestamp(data.first_observed_at)}</div>
          ) : (
            <div>No verified observations yet.</div>
          )}
          {data.last_price_change ? (
            <div>
              Last price change observed {timestamp(data.last_price_change)}
            </div>
          ) : (
            data.first_observed_at && <div>No price changes observed.</div>
          )}
          {data.items.map((item) => (
            <div key={item.id} className="price-update">
              {timestamp(item.observed_at)}
              <ChangeDetails item={item} kind="price" />
            </div>
          ))}
          {cursors.length > 0 && (
            <Button onClick={() => setCursors(cursors.slice(0, -1))}>
              Newer changes
            </Button>
          )}
          {data.has_more && (
            <Button
              onClick={() =>
                setCursors([...cursors, data.items[data.items.length - 1].id])
              }
            >
              Older changes
            </Button>
          )}
        </>
      )}
    </section>
  );
}

function SourceLink({ url, sources }: { url: string; sources: Source[] }) {
  const source = sources.find((s) => s.url === url);
  return (
    <div className="source-check">
      <a href={url} target="_blank" rel="noreferrer">
        {source?.name ?? "Published rate"}{" "}
        <ExternalLink size={12} aria-hidden />
      </a>
      {source?.stale && <strong>Stale</strong>}
      {source?.published_on && (
        <span className="publication">
          Published{" "}
          <time dateTime={source.published_on}>{source.published_on}</time>
        </span>
      )}
      {source?.checked_at && (
        <span>Checked {timestamp(source.checked_at)}</span>
      )}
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
            label(r.modality) +
              " minimum " +
              r.minimum +
              " " +
              (r.unit === "hour" || r.unit === "minute" ? "seconds" : r.unit),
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

function Comparison({
  model,
  sources,
  additional,
}: OfferingSources & { additional: string[] }) {
  const url = model.price_source;
  const reference = sources.find((source) => source.url === url);
  const rows = model.comparisons ?? [];
  const base = model.comparison_basis ?? model.prices;
  return (
    <div className="price-comparison">
      {base && url && rows.length > 0 ? (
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
              <tr>
                <th scope="row">
                  <SourceLink url={url} sources={sources} />
                </th>
                <td>{price(base.input)}</td>
                <td>{price(base.output)}</td>
                <td>{price(base.cache_read)}</td>
              </tr>
              {rows.map((row) => (
                <tr key={row.source}>
                  <th scope="row">
                    <SourceLink url={row.source} sources={sources} />
                  </th>
                  {(["input", "output", "cache_read"] as const).map((k) => (
                    <td
                      key={k}
                      className={
                        row.differences.includes(k) ? "price-conflict" : ""
                      }
                    >
                      {price(row[k])}
                      {row.differences.includes(k) && (
                        <AlertTriangle
                          size={13}
                          aria-label={"Different " + label(k)}
                        />
                      )}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        url && <SourceLink url={url} sources={sources} />
      )}
      {additional.map((link) => (
        <div key={link}>
          Additional charges <SourceLink url={link} sources={sources} />
        </div>
      ))}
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

export function PriceSources({
  model: m,
  sources,
  api,
}: OfferingSources & { api: string }) {
  const group = useId();
  if (m.access === "oauth_plan") return null;
  const additional = Array.from(
    new Set(m.tariff?.rates.flatMap((r) => (r.source ? [r.source] : []))),
  );
  const comparisons = m.comparisons ?? [];
  const primary = sources.find((s) => s.url === m.price_source);
  const count =
    Number(!!m.price_source) + additional.length + comparisons.length;
  const conflicts = conflictingSources(m, sources);
  const filters = { provider: m.provider, upstream_id: m.upstream_id };
  return (
    <section className="price-evidence" aria-label="Price sources">
      <div className="price-actions">
        {(m.has_rates || m.prices) && (
          <Disclosure
            group={group}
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
            title={
              <>
                {conflicts.size ? (
                  <AlertTriangle
                    size={15}
                    className="price-conflict"
                    aria-hidden
                  />
                ) : comparisons.length ? (
                  <Check size={15} className="price-verified" aria-hidden />
                ) : (
                  <Layers size={15} aria-hidden />
                )}
                {count} {count === 1 ? "source" : "sources"}
              </>
            }
          >
            <Comparison model={m} sources={sources} additional={additional} />
          </Disclosure>
        )}
        {!!m.routes?.length && (
          <Disclosure
            group={group}
            title={
              <>
                <MapPin size={15} aria-hidden />
                {m.routes.length} {m.routes.length === 1 ? "route" : "routes"}
              </>
            }
          >
            <div className="route-prices">
              {m.routes?.map((r) => (
                <div key={r.id}>
                  <strong>{r.id}</strong>
                  <div>
                    {r.tariff
                      ? r.tariff.rates
                          .map((t) => label(t.direction) + " " + price(t.price))
                          .join(" · ") + " per 1M tokens"
                      : "No published prices"}
                  </div>
                  {r.tariff?.effective_from && (
                    <span>Effective from {r.tariff.effective_from}</span>
                  )}
                  <SourceLink url={r.source} sources={sources} />
                </div>
              ))}
            </div>
          </Disclosure>
        )}
        <Disclosure
          group={group}
          title={
            <>
              <Clock3 size={15} aria-hidden />
              Price history
            </>
          }
        >
          {(open) =>
            open ? (
              <History model={m} api={api} />
            ) : (
              <div className="price-history">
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
