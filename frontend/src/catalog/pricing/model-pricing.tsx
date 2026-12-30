import { Skeleton } from "../../ui/atoms/skeleton";
import { RetryMessage } from "../../ui/molecules/retry-message";
import {
  useGetModel,
  type Offering,
  type Prices,
  type Rate,
  type CacheRatesWrite,
} from "../../api/catalog";
import { label, price, rateUnit } from "../format";
import { contextThreshold } from "../rules";

function timeRates(write?: CacheRatesWrite) {
  return write && typeof write === "object" ? write : {};
}

function TextPricing({
  rates,
  input,
  title: Section,
}: {
  rates: Prices;
  input?: Rate;
  title: "h2" | "h3";
}) {
  let writes = timeRates(input?.cache?.write);
  const rows = [rates, ...(rates.tiers ?? [])].map((row) => {
    if ("above_tokens" in row) {
      const rule = input?.overrides?.find(
        ({ when }) => contextThreshold(when) === row.above_tokens,
      );
      if (rule?.cache?.write != null) writes = timeRates(rule.cache.write);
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
      "input_audio",
      "output_audio",
    ] as const satisfies readonly (keyof Prices)[]
  ).filter((k) => rows.some(({ row }) => row[k] != null));
  const wide = columns.length + durations.length + Number(rows.length > 1) > 4;
  return (
    <>
      <Section>
        Pricing <small>USD per 1M tokens</small>
      </Section>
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

function MediaPricing({
  rates,
  additional,
  heading: Section,
}: {
  heading: "h2" | "h3";
  rates: Rate[];
  additional: boolean;
}) {
  const units = new Set(rates.map(rateUnit));
  const title = additional ? "Additional rates" : "Pricing";
  const groups = new Map<string, { name: string; value: string }[]>();
  const cells = rates.flatMap((rate) => {
    const unit = rateUnit(rate);
    const modality = label(rate.modality);
    const key = modality + (units.size > 1 ? " · per " + unit : "");
    const fees = [{ name: label(rate.direction), value: rate.price }];
    if (rate.cache?.read != null)
      fees.push({ name: "Cache read", value: rate.cache.read });
    if (typeof rate.cache?.write === "string")
      fees.push({ name: "Cache write", value: rate.cache.write });
    for (const [ttl, value] of Object.entries(timeRates(rate.cache?.write)))
      fees.push({ name: "Cache write · " + ttl, value });
    if (rate.reasoning != null)
      fees.push({ name: "Reasoning", value: rate.reasoning });
    groups.set(key, [...(groups.get(key) ?? []), ...fees]);
    return fees.map((fee) => ({
      ...fee,
      name: modality + " " + fee.name.toLowerCase(),
    }));
  });
  const compact = units.size === 1 && cells.length <= 3;
  return (
    <>
      <Section>
        {title}{" "}
        <small>USD{units.size === 1 ? " per " + rateUnit(rates[0]) : ""}</small>
      </Section>
      <div className="pricing media-pricing">
        <table aria-label={title}>
          {compact ? (
            <>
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
                    <td key={i}>{price(cell.value)}</td>
                  ))}
                </tr>
              </tbody>
            </>
          ) : (
            <tbody>
              {Array.from(groups, ([name, fees]) => (
                <tr key={name}>
                  <th scope="row">{name}</th>
                  <td>
                    <div className="media-fees">
                      {fees.map((fee, i) => (
                        <span key={i}>
                          <small>{fee.name}</small>
                          {price(fee.value)}
                        </span>
                      ))}
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          )}
        </table>
      </div>
    </>
  );
}

export function ModelPricing({
  model,
  compact,
}: {
  model: Offering;
  compact: boolean;
}) {
  const Section = compact ? "h3" : "h2";
  const needed =
    compact && !model.prices && !!model.has_rates && !model.details;
  const { data, isError, refetch } = useGetModel(
    { provider: model.provider, upstream_id: model.upstream_id },
    { query: { enabled: needed } },
  );
  const item = needed && data ? data.models[0] : model;
  const rates = item.details?.rates ?? [];
  const others = rates.filter(
    (r) => !item.prices || r.modality !== "text" || r.unit !== "token",
  );
  if (needed && !data) {
    return isError ? (
      <RetryMessage inline retry={() => void refetch()}>
        Could not load pricing.
      </RetryMessage>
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
      {item.prices && (
        <TextPricing
          title={Section}
          rates={item.prices}
          input={rates.find(
            (r) => r.modality === "text" && r.direction === "input",
          )}
        />
      )}
      {!!others.length && (
        <MediaPricing
          heading={Section}
          rates={others}
          additional={!!item.prices}
        />
      )}
    </>
  );
}
