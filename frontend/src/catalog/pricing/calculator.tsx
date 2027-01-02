"use client";

import { lazy, Suspense, useId, useRef, useState } from "react";
import { useWorkloadOptions } from "./use-workload-options";
import { useToggle } from "../use-page-options";
import { nextPriceCheck } from "./expiry";
import { PriceAttribution } from "./price-attribution";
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
import { Checkbox } from "../../ui/atoms/checkbox";
import { ChoiceField } from "../../ui/molecules/choice-field";
import { Skeleton } from "../../ui/atoms/skeleton";
import { NumberField } from "../../ui/molecules/number-field";
import { CatalogRetry } from "../catalog-retry";
import { billingUnit, key, label, price } from "../format";
import { condition } from "../rules";
import {
  choices,
  flags,
  type Numeric,
  switches,
  type Usage,
  usageFields,
} from "./usage";

const DateTimeField = lazy(async () => ({
  default: (await import("../../ui/molecules/date-time-field")).DateTimeField,
}));

function chargeName(line: Charge) {
  if (line.component === "input_tile_steps") return "Input tiles × steps";
  if (line.component === "output_tile_steps") return "Output tiles × steps";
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
  const { data, isError, error, refetch } = useEstimateCost(params, {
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
        <CatalogRetry error={error} inline retry={() => void refetch()}>
          Could not calculate this estimate.
        </CatalogRetry>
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
                  × {price(line.price)}{" "}
                  {line.unit === "tile_512" || line.unit === "tile_512_step"
                    ? "per"
                    : "/ " +
                      (line.quantity === 1000000
                        ? "1M"
                        : line.quantity.toLocaleString("en-US"))}{" "}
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
          {Array.from(new Set(data.lines.map((line) => line.source)), (url) => (
            <PriceAttribution
              key={url}
              model={model}
              sources={data.sources}
              chargeSource={url}
            />
          ))}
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
  const fields = usageFields(models);
  const { inputs, extra, defaults, durations, dimensions, explicit, perSong } =
    fields;
  const [options, select, restoreChoices] = useWorkloadOptions(models, fields);
  const { routes, expanded: showMore } = options;
  const [draft, setDraft] = useState<Usage>(defaults);
  const usage = { ...draft, ...options.values };
  const interactive = useHydrated();
  function restoreForm(form: HTMLFormElement | null) {
    if (!form) return;
    restoreChoices(form);
    // Read early edits before React updates the controlled quantities.
    const edits: Usage = {};
    const names: Numeric[] = [
      "requests",
      ...inputs.map(([name]) => name),
      ...extra.map(([name]) => name),
    ];
    for (const name of names) {
      const input = form.elements.namedItem(name);
      if (
        input instanceof HTMLInputElement &&
        input.value !== input.defaultValue
      )
        edits[name] = input.value === "" ? undefined : input.valueAsNumber;
    }
    if (Object.keys(edits).length)
      setDraft((values) => ({ ...values, ...edits }));
  }

  const advanced = useRef<HTMLFieldSetElement>(null);
  const [submitted, setSubmitted] = useState<typeof options>();
  const id = useId();
  function set<K extends keyof Usage>(name: K, value: Usage[K]) {
    setSubmitted(undefined);
    if (
      name === "at" ||
      name === "requests" ||
      inputs.some(([field]) => field === name) ||
      extra.some(([field]) => field === name)
    )
      setDraft({ ...draft, [name]: value });
    else select({ ...options, values: { ...options.values, [name]: value } });
  }
  function quantity(name: Numeric, title: string) {
    const measure = name.endsWith("_seconds") || name.endsWith("megapixels");
    return (
      <NumberField
        key={name}
        name={name}
        label={title}
        min={name === "requests" ? 1 : 0}
        max={
          name === "requests" ? 1000000 : measure ? 1000000000 : 1000000000000
        }
        decimal={measure}
        required={!interactive || name === "requests"}
        value={usage[name] ?? (interactive ? undefined : 0)}
        placeholder={
          name === "context_tokens"
            ? "Automatic"
            : name.endsWith("_used")
              ? "Unknown"
              : "0"
        }
        onChange={(value) => set(name, value)}
      />
    );
  }
  const form = (
    <form
      ref={interactive ? undefined : restoreForm}
      action={endpoint ? endpoint.origin + endpoint.pathname : undefined}
      onSubmit={(event) => {
        event.preventDefault();
        setSubmitted(options);
      }}
      aria-label="Usage per request"
    >
      {Object.entries(listing).map(([name, value]) => (
        <input key={name} type="hidden" name={name} value={value} />
      ))}
      {!perSong && (
        <p>
          Enter usage per request.
          {inputs.some(([field]) => field === "output_tiles") &&
            " Use billed 512 × 512 tiles. Enter diffusion steps separately."}
          {extra.some(([field]) => field.endsWith("_tokens")) &&
            " Count cached and reasoning tokens separately."}
        </p>
      )}
      <div className="usage-fields">
        {models.map((m, index) => {
          if (!m.routes?.length) return null;
          const hasDefault = !!(m.tariff || m.prices);
          return (
            <ChoiceField
              className="route-selector"
              key={key(m)}
              label={models.length === 1 ? "Route" : m.name + " route"}
              name="route"
              value={routes[index] ?? ""}
              requiredMessage={hasDefault ? undefined : "Select a route."}
              options={[
                ["", hasDefault ? "Default" : "Select a route"],
                ...m.routes.map((r): [string, string] => [
                  r.id,
                  r.id + (r.tariff ? "" : " · Price unknown"),
                ]),
              ]}
              choose={(route) => {
                setSubmitted(undefined);
                const next = [...routes];
                next[index] = route;
                select({ ...options, routes: next });
              }}
            />
          );
        })}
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
            <ChoiceField
              key={name}
              label={label(name)}
              name={name}
              value={usage[name] ?? base}
              options={[
                [base, base ? label(base) : "Choose"],
                ...[...options]
                  .filter((o) => o !== base)
                  .map((option): [string, string] => [option, option]),
              ]}
              choose={(value) => set(name, value || undefined)}
            />
          );
        })}
        {flags
          .filter((name) => dimensions.has(name))
          .map((name) => (
            <ChoiceField
              key={name}
              label={label(name)}
              name={name}
              value={usage[name]?.toString() ?? ""}
              options={[
                ["", "Choose"],
                ["true", "Yes"],
                ["false", "No"],
              ]}
              choose={(value) =>
                set(name, value === "" ? undefined : value === "true")
              }
            />
          ))}
      </div>
      {switches
        .filter((name) => dimensions.has(name))
        .map((name) => (
          <Checkbox
            key={name}
            name={name}
            checked={usage[name] ?? false}
            label={name === "batch" ? "Batch processing" : label(name)}
            onChange={(checked) => set(name, checked)}
          />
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
          aria-expanded={!!showMore}
          aria-controls={id}
          onClick={() => {
            const invalid =
              advanced.current?.querySelector<HTMLInputElement>(
                "input:invalid",
              );
            if (invalid) invalid.reportValidity();
            else select({ ...options, expanded: !showMore });
          }}
        >
          {extra.length ? "Cache and usage" : "Execution time"}{" "}
          <ChevronDown size={15} aria-hidden />
        </Button>
      ) : (
        <p>
          Calculate opens the estimate as JSON. Enter 0 for unused quantities.
        </p>
      )}
      <fieldset ref={advanced} hidden={!showMore} disabled={!showMore} id={id}>
        <div className="usage-fields">
          {extra.map(([name, title]) => quantity(name, title))}
          {durations.length > 0 && (
            <ChoiceField
              name="cache_ttl"
              label="Cache duration"
              value={usage.cache_ttl ?? ""}
              options={[
                ["", "Default"],
                ...durations.map((value): [string, string] => [value, value]),
              ]}
              choose={(value) => set("cache_ttl", value || undefined)}
            />
          )}
          {showMore !== undefined && (
            <Suspense fallback={<Skeleton className="time-field" />}>
              <DateTimeField
                label="Execution time (UTC)"
                onChange={(value) => set("at", value)}
              />
            </Suspense>
          )}
        </div>
        {explicit && (
          <Checkbox
            name="explicit_cache"
            label="Use explicit cache"
            checked={usage.explicit_cache ?? false}
            onChange={(checked) => set("explicit_cache", checked)}
          />
        )}
        <p>
          Leave time blank for now. Estimates apply the published rules for the
          selected time.
        </p>
      </fieldset>
      <Button className="calculate" type="submit">
        Calculate
      </Button>
    </form>
  );
  return (
    <>
      {form}
      {submitted &&
        submitted.values === options.values &&
        submitted.routes === options.routes && (
          <section
            className="cost-results"
            aria-label="Cost breakdown"
            aria-live="polite"
          >
            {models.map((m, index) => (
              <Breakdown
                key={key(m)}
                model={m}
                compare={models.length > 1}
                params={{
                  ...usage,
                  provider: m.provider,
                  upstream_id: m.upstream_id,
                  route: routes[index] || undefined,
                }}
              />
            ))}
          </section>
        )}
    </>
  );
}

export function CostCalculator({ models }: { models: Offering[] }) {
  const [open, setOpen] = useToggle("estimate");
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
