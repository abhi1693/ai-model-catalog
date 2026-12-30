"use client";
import { ModelPricing } from "./pricing";
import { ProviderIcon } from "./provider-icon";
import { CopyId } from "./copy-id";
import { ExternalLink, X, Check, Clock3 } from "lucide-react";
import { useEffect, type ReactNode } from "react";
import { useModal } from "./use-modal";
import type {
  Offering,
  Source,
  OfferingCapabilities,
  OfferingParameters,
} from "../api/catalog";
import { key, label, modelPath } from "./format";

function Flags({
  title: Section,
  flags,
  parameters = false,
}: {
  title: "h2" | "h3";
  flags?: OfferingCapabilities | OfferingParameters;
  parameters?: boolean;
}) {
  const supported = Object.entries(flags ?? {})
    .filter(([, enabled]) => enabled)
    .map(([key]) => key)
    .sort();
  if (!supported.length) return null;
  return (
    <>
      <Section>{parameters ? "Parameters" : "Capabilities"}</Section>
      <ul className="flags">
        {supported.map((key) => (
          <li key={key}>
            <Check size={15} aria-hidden />
            {parameters ? <code>{key}</code> : label(key)}
          </li>
        ))}
      </ul>
    </>
  );
}

export function Details({
  model: m,
  sources,
  models,
  choose,
  close,
}: {
  model: Offering;
  sources: Source[];
  models: Offering[];
  choose: (id: string) => void;
  close: () => void;
}) {
  const ref = useModal();
  useEffect(() => {
    ref.current?.scrollTo(0, 0);
  }, [m.upstream_id]);
  return (
    <dialog
      ref={ref}
      aria-labelledby="model-title"
      onCancel={close}
      onClick={(e) => {
        if (e.target === e.currentTarget) close();
      }}
    >
      <ModelArticle
        model={m}
        sources={sources}
        models={models}
        choose={choose}
        close={close}
      />
    </dialog>
  );
}

export function ModelArticle({
  model: m,
  sources,
  models = [],
  description,
  sidebar,
  extra,
  choose,
  close,
}: {
  model: Offering;
  sources: Source[];
  models?: Offering[];
  description?: string | null;
  sidebar?: ReactNode;
  extra?: ReactNode;
  choose?: (id: string) => void;
  close?: () => void;
}) {
  const Section = close ? "h3" : "h2";
  const Heading = close ? "h2" : "h1";
  const source = sources.find((s) => s.url === m.source);
  const limits = !!(m.context || m.output_limit);
  const media = !!(m.inputs?.length || m.outputs?.length);
  const sameId =
    m.canonical_id === m.upstream_id ||
    m.canonical_id === m.provider + "/" + m.upstream_id;
  return (
    <article>
      <div className="detail-head" role="group" aria-label="Model identity">
        <ProviderIcon id={m.provider} />
        <div className="identity">
          <Heading id="model-title">{m.name}</Heading>
          <div className="identity-meta">
            <span>{m.provider_name}</span>
            <CopyId
              key={m.upstream_id}
              value={sameId && m.canonical_id ? m.canonical_id : m.upstream_id}
            />
          </div>
        </div>
        <span className={"badge " + m.status}>{label(m.status)}</span>
        {close && (
          <button autoFocus aria-label="Close" className="icon" onClick={close}>
            <X size={20} />
          </button>
        )}
      </div>
      {description && <p className="model-description">{description}</p>}
      {m.retirement || m.replacements?.length || m.notice_source ? (
        <div className="retirement">
          <div>
            {m.retirement && (
              <strong>
                {m.status === "retired" ? "Retired" : "Retirement"} ·{" "}
                <time dateTime={m.retirement}>
                  {new Date(m.retirement).toLocaleDateString("en-US", {
                    timeZone: "UTC",
                    month: "short",
                    day: "numeric",
                    year: "numeric",
                  })}
                </time>
              </strong>
            )}
            {m.notice_source && (
              <a href={m.notice_source} rel="noreferrer" target="_blank">
                Deprecation notice <ExternalLink size={12} />
              </a>
            )}
          </div>
          {!!m.replacements?.length && (
            <div>
              Recommended{" "}
              {m.replacements.length === 1 ? "replacement" : "replacements"}
              {m.replacements.map((id) => {
                const target = models.find(
                  (other) =>
                    other.provider === m.provider && other.upstream_id === id,
                );
                if (!target) return <code key={id}>{id}</code>;
                return choose ? (
                  <button key={id} onClick={() => choose(key(target))}>
                    {id}
                  </button>
                ) : (
                  <a key={id} href={modelPath(target)}>
                    {id}
                  </a>
                );
              })}
            </div>
          )}
        </div>
      ) : null}

      <div className="detail-columns">
        <div className="detail-body">
          {m.access === "oauth_plan" && (
            <p className="plan-note">
              Subscription access · Usage is subject to your plan’s limits.
            </p>
          )}
          <ModelPricing model={m} compact={!!close} />
          {m.price_review && m.price_source && (
            <p>
              <a className="external" href={m.price_source}>
                Reviewed price · {m.price_review.reviewed}
                <ExternalLink size={13} />
              </a>
              {m.price_review.reason}
            </p>
          )}
          {(limits || media) && (
            <>
              <Section>
                {limits
                  ? media
                    ? "Limits and modalities"
                    : "Limits"
                  : "Modalities"}
              </Section>
              <dl>
                {m.context != null && (
                  <div>
                    <dt>Context window</dt>
                    <dd>{m.context.toLocaleString("en-US")}</dd>
                  </div>
                )}
                {m.output_limit != null && (
                  <div>
                    <dt>Max output</dt>
                    <dd>{m.output_limit.toLocaleString("en-US")}</dd>
                  </div>
                )}
                {!!m.inputs?.length && (
                  <div>
                    <dt>Input</dt>
                    <dd>{m.inputs.join(", ")}</dd>
                  </div>
                )}
                {!!m.outputs?.length && (
                  <div>
                    <dt>Output</dt>
                    <dd>{m.outputs.join(", ")}</dd>
                  </div>
                )}
              </dl>
            </>
          )}
          <Flags title={Section} flags={m.capabilities} />
          {m.capabilities?.reasoning !== false &&
            !!m.reasoning_efforts?.length && (
              <div className="efforts">
                <span>Reasoning effort</span>
                <ul aria-label="Reasoning effort">
                  {m.reasoning_efforts.map((value) => (
                    <li key={value}>{label(value)}</li>
                  ))}
                </ul>
              </div>
            )}
          <Flags title={Section} flags={m.parameters} parameters />
          {extra}
        </div>
        {sidebar}
      </div>
      <footer className="sources" role="group" aria-label="Sources">
        {m.canonical_id && !sameId && (
          <div className="canonical">
            Canonical ID <CopyId canonical value={m.canonical_id} />
          </div>
        )}
        <span className="origin">
          {close && (
            <a className="external" href={modelPath(m)}>
              Full specs
            </a>
          )}
          <a
            className="external"
            href={m.source}
            target="_blank"
            rel="noreferrer"
          >
            {source?.name ?? m.source}
            <ExternalLink size={13} />
          </a>
        </span>
        {source?.checked_at && (
          <time
            title={"Checked " + source.checked_at}
            dateTime={source.checked_at}
          >
            <Clock3 size={13} />
            {source.stale && "Stale · "}
            {new Date(source.checked_at).toLocaleString("en-US", {
              timeZone: "UTC",
              month: "short",
              day: "numeric",
              hour: "numeric",
              minute: "2-digit",
              hour12: false,
            })}{" "}
            UTC
          </time>
        )}
      </footer>
    </article>
  );
}
