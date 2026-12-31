"use client";

import { useId, useState } from "react";
import { nextPriceCheck } from "./expiry";
import { useHydrated } from "../../ui/atoms/use-hydrated";
import { Calculator, ChevronDown } from "lucide-react";
import {
  type Charge,
  type EstimateCostParams,
  getEstimateCostUrl,
  type Offering,
  useEstimateCost,
} from "../../api/catalog";
import { Button } from "../../ui/atoms/button";
import { RetryMessage } from "../../ui/molecules/retry-message";
import { billingUnit, key, label, price } from "../format";
import { condition } from "../rules";
import { choices, flags, switches, type Usage, usageFields } from "./usage";

function chargeName(line: Charge) {
  return line.unit === "song" ? "Songs" : label(line.component);
}

function Breakdown({
  model,
  params,
  compare,
}: {
  model: Offering;
  params: EstimateCostParams;
  compare: boolean;
}) {
  const { data, isError, refetch } = useEstimateCost(params, {
    query: {
      retry: false,
      refetchInterval: params.at
        ? false
        : ({ state }) => nextPriceCheck(state.data ? [state.data] : []),
    },
  });
  return (
    <div className="cost-result">
      {compare && (
        <strong>
          {model.provider_name} · {model.name}
        </strong>
      )}
      {isError ? (
        <RetryMessage inline retry={() => void refetch()}>
          Could not calculate this estimate.
        </RetryMessage>
      ) : !data ? (
        <span role="status">Calculating…</span>
      ) : (
        <>
          <div className="cost-total">
            <span>
              {data.total != null
                ? "Estimated cost"
                : data.lines.length
                  ? "Partial estimate"
                  : "Estimate unavailable"}
            </span>
            {!!data.lines.length && (
              <strong>{price(data.total ?? data.subtotal)} USD</strong>
            )}
          </div>
          {data.warnings.map((text, i) => (
            <p className="cost-warning" key={i}>
              {text.replaceAll("_", " ")}
            </p>
          ))}
          {data.lines.map((line) => (
            <div className="cost-line" key={line.component}>
              <div>
                <span>{chargeName(line)}</span>
                <small>
                  {Number(line.units).toLocaleString("en-US", {
                    maximumFractionDigits: 9,
                  })}{" "}
                  × {price(line.price)} /{" "}
                  {line.quantity === 1000000
                    ? "1M"
                    : line.quantity.toLocaleString("en-US")}{" "}
                  {billingUnit(line.unit, line.quantity)}
                </small>
              </div>
              <a
                title={"Rate source for " + chargeName(line)}
                href={line.source}
                rel="noreferrer"
                target="_blank"
              >
                {price(line.cost)}
              </a>
            </div>
          ))}
          {data.applied.length > 0 && (
            <p>Applied {data.applied.map(condition).join(" · ")}</p>
          )}
          <small>Rates at {data.at.slice(0, 16).replace("T", " ")} UTC</small>
        </>
      )}
    </div>
  );
}

export function WorkloadEditor({
  models,
  api,
}: {
  models: Offering[];
  api?: string;
}) {
  const listing = {
    provider: models[0].provider,
    upstream_id: models[0].upstream_id,
  };
  const endpoint = api && new URL(getEstimateCostUrl(listing), api);
  const { inputs, extra, defaults, durations, dimensions, explicit, perSong } =
    usageFields(models);
  const [usage, setUsage] = useState<Usage>(defaults);
  const [routes, setRoutes] = useState<Record<string, string>>({});
  const interactive = useHydrated();
  const [showMore, setMore] = useState(false);
  const [submitted, setSubmitted] = useState(false);
  const id = useId();
  function set<K extends keyof Usage>(name: K, value: Usage[K]) {
    setSubmitted(false);
    setUsage({ ...usage, [name]: value });
  }
  function quantity(name: keyof Usage, title: string) {
    const measure = name.endsWith("_seconds") || name.endsWith("megapixels");
    return (
      <label key={name}>
        {title}
        <input
          type="number"
          name={name}
          min={name === "requests" ? 1 : 0}
          required={!interactive || name === "requests"}
          step={measure ? "any" : 1}
          max={
            name === "requests" ? 1000000 : measure ? 1000000000 : 1000000000000
          }
          inputMode={measure ? "decimal" : "numeric"}
          value={usage[name]?.toString() ?? (interactive ? "" : 0)}
          placeholder={
            name === "context_tokens"
              ? "Automatic"
              : name.endsWith("_used")
                ? "Unknown"
                : "0"
          }
          onChange={(e) =>
            set(
              name,
              e.target.value === "" ? undefined : e.target.valueAsNumber,
            )
          }
        />
      </label>
    );
  }
  return (
    <>
      <form
        action={endpoint ? endpoint.origin + endpoint.pathname : undefined}
        onSubmit={(event) => {
          event.preventDefault();
          setSubmitted(true);
        }}
        aria-label="Usage per request"
      >
        {Object.entries(listing).map(([name, value]) => (
          <input key={name} type="hidden" name={name} value={value} />
        ))}
        {!perSong && (
          <p>
            Enter usage per request.
            {extra.some(([field]) => field.endsWith("_tokens")) &&
              " Count cached and reasoning tokens separately."}
          </p>
        )}
        <div className="usage-fields">
          {models
            .filter((m) => m.routes?.length)
            .map((m) => (
              <label className="route-selector" key={key(m)}>
                {models.length === 1 ? "Route" : m.name + " route"}
                <select
                  name="route"
                  value={routes[key(m)] ?? ""}
                  required={!m.tariff && !m.prices}
                  onChange={(e) => {
                    setSubmitted(false);
                    setRoutes({ ...routes, [key(m)]: e.target.value });
                  }}
                >
                  <option value="" disabled={!interactive}>
                    {m.tariff || m.prices ? "Default" : "Select a route"}
                  </option>
                  {m.routes?.map((r) => (
                    <option key={r.id} value={r.id}>
                      {r.id}
                      {!r.tariff ? " · Price unknown" : ""}
                    </option>
                  ))}
                </select>
              </label>
            ))}
          {inputs.map(([name, title]) => quantity(name, title))}
          {quantity("requests", perSong ? "Songs" : "Requests")}
          {choices.map((name) => {
            const options = dimensions.get(name);
            if (!options?.size) return null;
            const base =
              name === "service_tier"
                ? "standard"
                : name === "region"
                  ? "global"
                  : name === "completion_window"
                    ? "soonest"
                    : "";
            return (
              <label key={name}>
                {label(name)}
                <select
                  name={name}
                  value={usage[name] ?? base}
                  onChange={(e) => set(name, e.target.value || undefined)}
                >
                  <option value={base} disabled={!interactive && !base}>
                    {base ? label(base) : "Choose"}
                  </option>
                  {[...options]
                    .filter((o) => o !== base)
                    .map((option) => (
                      <option key={option} value={option}>
                        {option}
                      </option>
                    ))}
                </select>
              </label>
            );
          })}
          {flags
            .filter((name) => dimensions.has(name))
            .map((name) => (
              <label key={name}>
                {label(name)}
                <select
                  name={name}
                  value={usage[name]?.toString() ?? ""}
                  onChange={(e) =>
                    set(
                      name,
                      e.target.value === ""
                        ? undefined
                        : e.target.value === "true",
                    )
                  }
                >
                  <option value="" disabled={!interactive}>
                    Choose
                  </option>
                  <option value="true">Yes</option>
                  <option value="false">No</option>
                </select>
              </label>
            ))}
        </div>
        {switches
          .filter((name) => dimensions.has(name))
          .map((name) => (
            <label className="usage-check" key={name}>
              <input
                type="checkbox"
                name={name}
                checked={usage[name] ?? false}
                onChange={(e) => set(name, e.target.checked)}
              />
              {name === "batch" ? "Batch processing" : label(name)}
            </label>
          ))}
        {inputs.some(([key]) => key === "video_tokens") && (
          <p>
            Use the provider’s billed token count, including any video input and
            minimum duration charge.
          </p>
        )}
        {interactive ? (
          <Button
            className="usage-more"
            aria-expanded={showMore}
            aria-controls={id}
            onClick={() => setMore(!showMore)}
          >
            {extra.length ? "Cache and usage" : "Execution time"}{" "}
            <ChevronDown size={15} aria-hidden />
          </Button>
        ) : (
          <p>
            Calculate opens the estimate as JSON. Enter 0 for unused quantities.
          </p>
        )}
        <fieldset hidden={!showMore} disabled={!showMore} id={id}>
          <div className="usage-fields">
            {extra.map(([name, title]) => quantity(name, title))}
            {durations.length > 0 && (
              <label>
                Cache duration
                <select
                  value={usage.cache_ttl ?? ""}
                  onChange={(e) =>
                    set("cache_ttl", e.target.value || undefined)
                  }
                >
                  <option value="">Default</option>
                  {durations.map((value) => (
                    <option key={value}>{value}</option>
                  ))}
                </select>
              </label>
            )}
            <label>
              Execution time (UTC)
              <input
                type="datetime-local"
                value={usage.at?.slice(0, 16) ?? ""}
                onChange={(e) =>
                  set("at", e.target.value ? e.target.value + "Z" : undefined)
                }
              />
            </label>
          </div>
          {explicit && (
            <label className="usage-check">
              <input
                type="checkbox"
                checked={usage.explicit_cache ?? false}
                onChange={(e) => set("explicit_cache", e.target.checked)}
              />
              Use explicit cache
            </label>
          )}
          <p>
            Leave time blank for now. Estimates apply the published rules for
            the selected time.
          </p>
        </fieldset>
        <Button className="calculate" type="submit">
          Calculate
        </Button>
      </form>
      {submitted && (
        <section
          className="cost-results"
          aria-label="Cost breakdown"
          aria-live="polite"
        >
          {models.map((m) => (
            <Breakdown
              key={key(m)}
              model={m}
              compare={models.length > 1}
              params={{
                ...usage,
                provider: m.provider,
                upstream_id: m.upstream_id,
                route: routes[key(m)] || undefined,
              }}
            />
          ))}
        </section>
      )}
    </>
  );
}

export function CostCalculator({ models }: { models: Offering[] }) {
  const [open, setOpen] = useState(false);
  const id = useId();
  if (
    !models.some((m) => m.access !== "oauth_plan" && (m.prices || m.has_rates))
  )
    return null;
  return (
    <div className="cost-calculator">
      <Button
        className="cost-toggle"
        aria-expanded={open}
        aria-controls={id}
        onClick={() => setOpen(!open)}
      >
        <Calculator size={16} aria-hidden /> Estimate cost{" "}
        <ChevronDown size={16} aria-hidden />
      </Button>
      <div hidden={!open} id={id}>
        {open && (
          <WorkloadEditor
            models={models}
            key={JSON.stringify(models.map(key))}
          />
        )}
      </div>
    </div>
  );
}
