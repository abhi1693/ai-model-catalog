import { ModelSupport } from "./model-support";
import { ListingSource } from "./listing-source";
import { ProtocolOptions } from "./protocol-options";
import { CopyField } from "../../ui/molecules/copy-field";
import { ExternalLink } from "lucide-react";
import type {
  ModelMetadata,
  Offering,
  Reference,
  Source,
} from "../../api/catalog";
import { label, sameModelId } from "../format";
import { fields, modeSettings } from "../rules";

function referenceTitle({
  url,
  label: caption,
  type,
  format,
  quantization,
}: Reference) {
  const variant = quantization?.trim().toUpperCase();
  let title =
    caption?.trim() || (type && label(type)) || format || new URL(url).hostname;
  if (variant) {
    const suffix = "(" + variant + ")";
    if (title.toUpperCase().endsWith(suffix))
      title = title.slice(0, -suffix.length).trim();
  }
  return { url, title, variant };
}

function References({
  refs = [],
  weights = false,
}: {
  refs?: Reference[];
  weights?: boolean;
}) {
  const items = refs
    .filter(({ url }) => url.startsWith("https://") && URL.canParse(url))
    .map(referenceTitle);
  if (!items.length) return null;
  // Show a shared host once when its weight files differ only by precision.
  const shared =
    weights &&
    items.every(({ title, variant }) => variant && title === items[0].title);
  return (
    <div className="reference-links">
      <dt>
        {shared ? items[0].title : weights ? "Weight files" : "Resources"}
      </dt>
      <dd>
        {items.map(({ url, title, variant }, i) => {
          const fullName = variant ? title + " " + variant : title;
          return (
            <a
              key={url + i}
              href={url}
              rel="noreferrer"
              target="_blank"
              aria-label={shared ? fullName : undefined}
            >
              <span>{shared ? variant : fullName}</span>
              <ExternalLink size={12} aria-hidden />
            </a>
          );
        })}
      </dd>
    </div>
  );
}

function attributes(value: unknown): string {
  if (value === false || value == null) return "";
  if (Array.isArray(value))
    return value.map(attributes).filter(Boolean).join(", ");
  if (typeof value === "number" || typeof value === "string" || value === true)
    return String(value);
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
  sources,
  metadata,
}: {
  model: Offering;
  sources: Source[];
  metadata?: ModelMetadata;
}) {
  const d = m.details;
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
  return (
    <section className="specs" aria-label="Full specifications">
      <h2>Model details</h2>
      <dl className="facts">
        {facts.map(([name, value]) => (
          <div key={name}>
            <dt>{name}</dt>
            <dd>{value}</dd>
          </div>
        ))}
        {m.canonical_id && !sameModelId(m) && (
          <div>
            <dt>Canonical ID</dt>
            <dd>
              <CopyField subject="canonical ID" value={m.canonical_id} />
            </dd>
          </div>
        )}
        <div>
          <dt>Listing source</dt>
          <dd className="listing-source">
            <ListingSource model={m} sources={sources} />
          </dd>
        </div>
        <References refs={metadata?.weights} weights />
        <References refs={metadata?.links} />
      </dl>
      <ModelSupport model={m} />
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

export function ModelEvidence({ metadata }: { metadata?: ModelMetadata }) {
  const benchmarks = metadata?.benchmarks ?? [];
  return (
    <>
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
