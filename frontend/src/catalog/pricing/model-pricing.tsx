import { RateNotes } from "./evidence";
import { PriceAttribution } from "./price-attribution";
import { CostCalculator } from "./calculator";
import { nextPriceCheck } from "./expiry";
import { Skeleton } from "../../ui/atoms/skeleton";
import { CatalogRetry } from "../catalog-retry";
import {
  type CacheRatesWrite,
  type Offering,
  type Prices,
  type Rate,
  type Source,
  useGetModel,
} from "../../api/catalog";
import { label, missingRates, price, rateLabel, rateUnit } from "../format";
import { contextThreshold } from "../rules";

function timeRates(write?: CacheRatesWrite) {
  return write && typeof write === "object" ? write : {};
}

function TextPricing({ rates, input }: { rates: Prices; input?: Rate }) {
  let writes = timeRates(input?.cache?.write);
  const rows = [rates, ...(rates.tiers ?? [])].map((row) => {
    if ("above_tokens" in row) {
      for (const rule of input?.overrides ?? []) {
        if (contextThreshold(rule.when) !== row.above_tokens) continue;
        if (rule.replace_cache || rule.cache?.write != null)
          writes = timeRates(rule.cache?.write);
      }
    }
    return { row, writes };
  });
  const durations = [
    ...new Set(rows.flatMap(({ writes }) => Object.keys(writes))),
  ];
  const columns = (
    [
      "input",
      "output",
      "cache_read",
      "cache_write",
      "reasoning",
    ] as const satisfies readonly (keyof Prices)[]
  ).filter((k) => rows.some(({ row }) => row[k] != null));
  const wide = columns.length + durations.length + Number(rows.length > 1) > 4;
  return (
    <>
      <div className={wide ? "pricing wide-pricing" : "pricing"}>
        <table aria-label="Pricing">
          <thead>
            <tr>
              {rows.length > 1 && <th scope="col">Context</th>}
              {columns.map((k) => (
                <th scope="col" key={k}>
                  {label(k)}
                </th>
              ))}
              {durations.map((ttl) => (
                <th scope="col" key={ttl}>
                  Cache write · {ttl}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map(({ row, writes }, i) => (
              <tr key={i}>
                {rows.length > 1 && (
                  <th scope="row">
                    {"above_tokens" in row
                      ? "> " + row.above_tokens.toLocaleString("en-US")
                      : "Base"}
                  </th>
                )}
                {columns.map((k) => (
                  <td key={k}>{price(row[k])}</td>
                ))}
                {durations.map((ttl) => (
                  <td key={ttl}>{price(writes[ttl])}</td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {wide && (
        <div className="pricing narrow-pricing">
          <table aria-label="Pricing">
            <thead>
              <tr>
                <th scope="col">Rate</th>
                {rows.map(({ row }, i) => (
                  <th scope="col" key={i}>
                    {"above_tokens" in row
                      ? "> " + row.above_tokens.toLocaleString("en-US")
                      : "Base"}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {columns.map((k) => (
                <tr key={k}>
                  <th scope="row">{label(k)}</th>
                  {rows.map(({ row }, i) => (
                    <td key={i}>{price(row[k])}</td>
                  ))}
                </tr>
              ))}
              {durations.map((ttl) => (
                <tr key={ttl}>
                  <th scope="row">Cache write · {ttl}</th>
                  {rows.map(({ writes }, i) => (
                    <td key={i}>{price(writes[ttl])}</td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </>
  );
}

function rateFees(rate: Rate) {
  const fees = new Map<string, string>();
  if (rate.additional_unit_price != null) {
    fees.set("First output MP", price(rate.price));
    fees.set("Additional output MP", price(rate.additional_unit_price));
    return fees;
  }
  fees.set(
    label(rate.direction),
    (rate.require_match ? "From " : "") + price(rate.price),
  );
  const cache = rate.cache;
  if (cache?.read != null) fees.set("Cache read", price(cache.read));
  if (typeof cache?.write === "string")
    fees.set("Cache write", price(cache.write));
  for (const [ttl, amount] of Object.entries(timeRates(cache?.write)))
    fees.set("Cache write · " + ttl, price(amount));
  if (rate.reasoning != null) fees.set("Reasoning", price(rate.reasoning));
  if (rate.included_daily != null)
    fees.set(
      "Included",
      rate.included_daily.toLocaleString("en-US") + " per day",
    );
  if (rate.included_monthly != null)
    fees.set(
      "Included",
      rate.included_monthly.toLocaleString("en-US") + " per month (shared)",
    );
  return fees;
}

function UnitTable({
  title,
  unit,
  rates,
}: {
  title: string;
  unit: string;
  rates: Rate[];
}) {
  const rows = new Map<string, Map<string, string>>();
  for (const rate of rates) {
    const name = label(rate.modality);
    const fees = rows.get(name) ?? new Map<string, string>();
    for (const [key, value] of rateFees(rate)) fees.set(key, value);
    rows.set(name, fees);
  }
  const columns = [
    ...new Set([...rows.values()].flatMap((fees) => [...fees.keys()])),
  ];
  return (
    <div className="pricing unit-table">
      <table aria-label={title + " per " + unit}>
        <thead>
          <tr>
            <th scope="col">Per {unit}</th>
            {columns.map((c) => (
              <th scope="col" key={c}>
                {c}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {Array.from(rows, ([name, fees]) => (
            <tr key={name}>
              <th scope="row">{name}</th>
              {columns.map((c) => (
                <td
                  className={c === "Included" ? "allowance" : undefined}
                  key={c}
                >
                  {fees.get(c) ?? "—"}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function MediaPricing({
  rates,
  additional,
  heading: Section,
}: {
  heading: "h2" | "h3";
  rates: Rate[];
  additional: boolean;
}) {
  const title = additional ? "Additional rates" : "Pricing";
  const groups = new Map<string, Rate[]>();
  const perTileAndStep =
    rates.length === 2 &&
    rates.some((r) => r.unit === "tile_512") &&
    rates.some((r) => r.unit === "step");
  const cells = rates.flatMap((rate) => {
    const unit = rateUnit(rate);
    groups.set(unit, [...(groups.get(unit) ?? []), rate]);
    return Array.from(rateFees(rate), ([name, value]) => ({
      name: perTileAndStep
        ? "Per " + unit
        : rate.additional_unit_price == null
          ? rateLabel(rate, name)
          : name,
      value,
    }));
  });
  const compact =
    (groups.size === 1 || perTileAndStep) &&
    cells.length <= 3 &&
    !rates.some((r) => r.included_daily != null || r.included_monthly != null);
  return (
    <>
      <Section>
        {title}{" "}
        <small>
          USD{compact && !perTileAndStep ? " per " + rateUnit(rates[0]) : ""}
        </small>
      </Section>
      {compact ? (
        <div className="pricing media-pricing">
          <table aria-label={title}>
            <thead>
              <tr>
                {cells.map((cell, i) => (
                  <th scope="col" key={i}>
                    {cell.name}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              <tr>
                {cells.map((cell, i) => (
                  <td key={i}>{cell.value}</td>
                ))}
              </tr>
            </tbody>
          </table>
        </div>
      ) : (
        Array.from(groups, ([unit, rows]) => (
          <UnitTable key={unit} title={title} unit={unit} rates={rows} />
        ))
      )}
    </>
  );
}

export function ModelPricing({
  model,
  compact,
  sources = [],
}: {
  model: Offering;
  compact: boolean;
  sources?: Source[];
}) {
  const Section = compact ? "h3" : "h2";
  const needed = compact && !!model.has_rates && !model.tariff;
  const { data, isError, error, refetch } = useGetModel(
    { provider: model.provider, upstream_id: model.upstream_id },
    {
      query: {
        enabled: needed,
        refetchInterval: ({ state }) => nextPriceCheck(state.data?.models),
      },
    },
  );
  const item = needed && data ? data.models[0] : model;
  const attribution = (
    <PriceAttribution
      model={item}
      sources={needed && data ? data.sources : sources}
    />
  );
  const heading = (
    <Section>
      Pricing <small>USD per 1M tokens</small>
    </Section>
  );
  const rates = item.current_rates ?? item.tariff?.rates ?? [];
  const others = rates.filter(
    (r) => !item.prices || r.modality !== "text" || r.unit !== "token",
  );
  if (needed && !data && !model.prices) {
    return isError ? (
      <CatalogRetry error={error} inline retry={() => void refetch()}>
        Could not load pricing.
      </CatalogRetry>
    ) : (
      <>
        <Section>Pricing</Section>
        <div
          className={
            "pricing rate-loader" +
            (model.base_rates?.length === 2 ? " pair-loader" : "")
          }
          role="status"
          aria-label="Loading pricing"
        >
          {Array.from(
            { length: model.base_rates?.length === 2 ? 4 : 12 },
            (_, i) => (
              <Skeleton key={i} />
            ),
          )}
        </div>
      </>
    );
  }
  return (
    <>
      {!item.prices && !others.length && item.access !== "oauth_plan" && (
        <>
          <Section>Pricing</Section>
          <p className="listing-summary">
            {item.routes?.length
              ? "Select a route to estimate the price."
              : (missingRates(item) ??
                "No verified rate is available for this listing.")}
          </p>
        </>
      )}
      {item.prices && (
        <>
          {compact ? (
            <div className="preview-price-heading">
              {heading}
              {attribution}
            </div>
          ) : (
            heading
          )}
          <TextPricing
            rates={item.prices}
            input={rates.find(
              (r) => r.modality === "text" && r.direction === "input",
            )}
          />
          {!compact && attribution}
          <RateNotes model={item} compact={compact} />
        </>
      )}
      {!!others.length && (
        <MediaPricing
          heading={Section}
          rates={others}
          additional={!!item.prices}
        />
      )}
      {!item.prices && attribution}
      {!item.prices && <RateNotes model={item} compact={compact} />}
      {compact && <CostCalculator models={[item]} />}
    </>
  );
}
