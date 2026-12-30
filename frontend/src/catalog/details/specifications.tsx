import { ProtocolOptions } from "./protocol-options";
import { CopyField } from "../../ui/molecules/copy-field";
import { ExternalLink } from "lucide-react";
import type { Offering, ModelMetadata, Reference } from "../../api/catalog";
import { label, rateUnit } from "../format";
import {
  condition,
  factors,
  charges,
  fields,
  contextThreshold,
  modeSettings,
} from "../rules";

function references(refs: Reference[] = []) {
  return refs
    .filter((r) => r.url.startsWith("https://"))
    .map(({ url, format, label: caption, type, quantization }, i) => (
      <a
        key={url + i}
        className="external"
        href={url}
        rel="noreferrer"
        target="_blank"
      >
        {[caption ?? type ?? format ?? url, quantization]
          .filter(Boolean)
          .join(" · ")}
        <ExternalLink size={13} />
      </a>
    ));
}

function attributes(value: unknown): string {
  if (value === false || value == null) return "";
  if (Array.isArray(value))
    return value.map(attributes).filter(Boolean).join(", ");
  if (typeof value !== "object") return String(value);
  return fields(value)
    .flatMap(([key, item]) => {
      if (key === "supported") return [];
      if (item === true) return [label(key)];
      const content = attributes(item);
      return content ? [label(key) + " · " + content] : [];
    })
    .join(" / ");
}

function supportedOptions(value: unknown, prefix = ""): [string, string][] {
  if (
    fields(value).some(([key, item]) => key === "supported" && item === false)
  )
    return [];
  return fields(value).flatMap(([key, item]): [string, string][] => {
    if (key === "supported" || !item) return [];
    const name = prefix + label(key);
    if (typeof item === "object" && !Array.isArray(item))
      return supportedOptions(item, name + " · ");
    const text = item === true ? "Supported" : attributes(item);
    return text ? [[name, text]] : [];
  });
}

export function Specifications({
  model: m,
  metadata,
}: {
  model: Offering;
  metadata?: ModelMetadata;
}) {
  const d = m.details;
  const links = [
    ...references(metadata?.weights),
    ...references(metadata?.links),
  ];

  const facts = [
    ["Model type", m.model_type && label(m.model_type)],
    ["Family", m.family ?? metadata?.family],
    ["Release date", d?.release_date ?? metadata?.release_date],
    ["Knowledge cutoff", d?.knowledge ?? metadata?.knowledge],
    [
      "Last updated",
      (d?.last_updated ?? metadata?.last_updated) !==
      (d?.release_date ?? metadata?.release_date)
        ? (d?.last_updated ?? metadata?.last_updated)
        : null,
    ],
    ["License", metadata?.license],
    ["Weights", m.open_weights || metadata?.open_weights ? "Open" : null],
    ["Max input", m.input_limit?.toLocaleString("en-US")],
    [
      "Max request",
      d?.request_bytes && d.request_bytes.toLocaleString("en-US") + " bytes",
    ],
    ["Service tiers", d?.service_tiers?.join(", ")],
  ].filter(([, value]) => value);
  const extras = [
    ["Input formats", d?.input_formats.join(", ")],
    ["Output formats", d?.output_formats.join(", ")],
    ["File limits", attributes(d?.file_limits)],
    ["Caching", typeof d?.cache === "object" && attributes(d?.cache)],
  ].filter(([, value]) => value);
  const modes = Object.entries(d?.modes ?? {});
  if (!d && !facts.length && !links.length) return null;
  return (
    <section className="specs" aria-label="Full specifications">
      {facts.length > 0 && <h2>Model details</h2>}
      {!!facts.length && (
        <dl className="facts">
          {facts.map(([name, value]) => (
            <div key={name}>
              <dt>{name}</dt>
              <dd>{value}</dd>
            </div>
          ))}
        </dl>
      )}
      {!!links.length && <div className="reference-links">{links}</div>}
      {d && Object.keys(d.protocols).length > 0 && (
        <>
          <h2>API protocols</h2>
          <div className="protocol-list">
            {Object.entries(d.protocols).map(([name, api]) => (
              <div className="protocol" key={name}>
                <div>
                  <code>{name}</code>
                  {name === d.recommended_api && <span>Recommended</span>}
                </div>
                <CopyField value={api.base_url} subject={name + " base URL"} />
                {api.path && <code>{api.path}</code>}
                {Object.entries(api.sdk).map(([key, pkg]) => (
                  <div key={key}>
                    <span>
                      {{ aisdk: "AI SDK", opencodeai: "OpenCode" }[key] ?? key}
                    </span>
                    <code>{pkg}</code>
                  </div>
                ))}
                <ApiOptions
                  values={[
                    ...supportedOptions(api.capabilities),
                    ...supportedOptions(api.compatibility),
                  ]}
                />
              </div>
            ))}
          </div>
        </>
      )}
      {!!modes.length && (
        <>
          <h2>Modes</h2>
          <div className="spec-lines">
            {modes.map(([name, mode]) => (
              <div key={name}>
                <span>{label(name)}</span>
                <div className="mode-settings">
                  {modeSettings(mode).map((setting) => (
                    <code key={setting}>{setting}</code>
                  ))}
                </div>
              </div>
            ))}
          </div>
        </>
      )}
      {!!extras.length && (
        <>
          <h2>Request and response</h2>
          <div className="spec-lines">
            {extras.map(([name, value]) => (
              <div key={String(name)}>
                <span>{name}</span>
                <code>{value}</code>
              </div>
            ))}
          </div>
        </>
      )}
    </section>
  );
}

export function ModelEvidence({
  model,
  metadata,
}: {
  model: Offering;
  metadata?: ModelMetadata;
}) {
  const d = model.details;
  const benchmarks = metadata?.benchmarks ?? [];
  const rules = d?.multipliers ?? [];
  const overrides =
    d?.rates?.flatMap((rate) =>
      (rate.overrides ?? [])
        .filter((change) => {
          // A simple text threshold is already in the main pricing table.
          const threshold = contextThreshold(change.when);
          return (
            rate.modality !== "text" ||
            rate.unit !== "token" ||
            change.cache?.explicit ||
            change.cache?.storage != null ||
            !model.prices?.tiers?.some(
              (tier) => tier.above_tokens === threshold,
            )
          );
        })
        .map((change) => ({
          condition: condition(change.when),
          change:
            label(rate.modality) +
            " " +
            rate.direction +
            " · " +
            charges(change) +
            " per " +
            rateUnit(rate),
        })),
    ) ?? [];

  return (
    <>
      {!!(rules.length || overrides.length) && (
        <>
          <h2>Pricing conditions</h2>
          <div className="spec-lines">
            {overrides.map(({ condition, change }, i) => (
              <div key={i}>
                <span>{condition}</span>
                <strong>{change}</strong>
              </div>
            ))}
            {rules.map((r, i) => (
              <div key={i}>
                <span>{condition(r.when)}</span>
                <strong>{factors(r.factor)}</strong>
              </div>
            ))}
          </div>
        </>
      )}
      {!!benchmarks.length && (
        <>
          <h2>Reported benchmarks</h2>
          <div className="spec-lines benchmarks">
            {benchmarks.map((b, i) => (
              <div key={i}>
                <span>
                  {[b.name, b.variant, b.version, b.dataset, b.harness]
                    .filter(Boolean)
                    .join(" · ")}
                </span>
                <span>
                  <strong>
                    {b.score} {b.metric}
                  </strong>{" "}
                  {b.date}{" "}
                  {b.source.startsWith("https://") ? (
                    <a
                      className="external"
                      href={b.source}
                      target="_blank"
                      rel="noreferrer"
                    >
                      Source
                      <ExternalLink size={12} />
                    </a>
                  ) : (
                    b.source
                  )}
                </span>
              </div>
            ))}
          </div>
        </>
      )}
    </>
  );
}

function ApiOptions({ values }: { values: [string, string][] }) {
  if (!values.length) return null;
  return (
    <ProtocolOptions>
      <dl>
        {values.map(([name, value], i) => (
          <div key={name + i}>
            <dt>{name}</dt>
            <dd>{value}</dd>
          </div>
        ))}
      </dl>
    </ProtocolOptions>
  );
}
