"use client";
import { Button } from "../../ui/atoms/button";
import { IconButton } from "../../ui/molecules/icon-button";
import { StatusBadge } from "../status-badge";
import { PriceSources } from "../pricing/evidence";
import { PricingConditions } from "../pricing/conditions";
import { ModelPricing } from "../pricing/model-pricing";
import { ProviderIcon } from "../providers/provider-icon";
import { CopyField } from "../../ui/molecules/copy-field";
import { ExternalLink, X } from "lucide-react";
import { ModelSupport } from "./model-support";
import { ListingSource } from "./listing-source";
import type { ReactNode } from "react";

import type { Offering, Source } from "../../api/catalog";
import { key, modelPath, sameModelId } from "../format";

export function ModelArticle({
  model: m,
  sources,
  models = [],
  apiOrigin,
  description,
  sidebar,
  extra,
  choose,
  close,
}: {
  model: Offering;
  sources: Source[];
  models?: Offering[];
  apiOrigin?: string;
  description?: string | null;
  sidebar?: ReactNode;
  extra?: ReactNode;
  choose?: (id: string) => void;
  close?: () => void;
}) {
  const Section = close ? "h3" : "h2";
  const Heading = close ? "h2" : "h1";
  const limits = !!(m.context || m.output_limit);
  const media = !!(m.inputs?.length || m.outputs?.length);
  const sameId = sameModelId(m);
  const retirementSummary =
    !close && description && description !== m.summary && m.status === "retired"
      ? m.summary
      : null;
  return (
    <article>
      <div className="detail-head" role="group" aria-label="Model identity">
        <ProviderIcon id={m.provider} iconKey={m.provider_icon_key} />
        <div className="identity">
          <Heading id="model-title" tabIndex={close ? -1 : undefined}>
            {m.name}
          </Heading>
          <div className="identity-meta">
            <span>{m.provider_name}</span>
            <CopyField
              subject="model ID"
              key={m.upstream_id}
              value={sameId && m.canonical_id ? m.canonical_id : m.upstream_id}
            />
          </div>
        </div>
        <StatusBadge status={m.status} />
        {close && (
          <IconButton label="Close" icon={X} size={20} onClick={close} />
        )}
      </div>
      {!close && (description || m.summary) && (
        <p className="model-description">{description ?? m.summary}</p>
      )}
      {m.retirement || m.replacements?.length || m.notice_source ? (
        <div className="retirement">
          <div>
            {!m.retirement && retirementSummary && (
              <strong>{retirementSummary}</strong>
            )}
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
                {m.notice_retained ? "Earlier notice" : "Deprecation notice"}{" "}
                <ExternalLink size={12} />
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
                  <Button key={id} onClick={() => choose(key(target))}>
                    {id}
                  </Button>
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
          {close && m.summary && <p className="listing-summary">{m.summary}</p>}
          {m.access === "oauth_plan" && (
            <p className="plan-note">
              Subscription access · Usage is subject to your plan’s limits.
            </p>
          )}
          <ModelPricing model={m} sources={sources} compact={!!close} />
          {!close && apiOrigin && (
            <PriceSources model={m} sources={sources} api={apiOrigin} />
          )}
          {m.price_review && m.price_source && (
            <p>
              <a className="external" href={m.price_source}>
                Reviewed price · {m.price_review.reviewed}
                <ExternalLink size={13} />
              </a>
              {m.price_review.reason}
            </p>
          )}
          {!close && <PricingConditions model={m} />}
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
          {close && <ModelSupport model={m} preview />}
          {extra}
        </div>
        {sidebar}
      </div>
      {close && (
        <footer className="sources" role="group" aria-label="Sources">
          {m.canonical_id && !sameId && (
            <div className="canonical">
              Canonical ID{" "}
              <CopyField subject="canonical ID" value={m.canonical_id} />
            </div>
          )}
          <ListingSource model={m} sources={sources} preview />
        </footer>
      )}
    </article>
  );
}
