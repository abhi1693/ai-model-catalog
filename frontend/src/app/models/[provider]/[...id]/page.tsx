import "../../../../ui/fields.css";
import "../../../../catalog/details/article.css";
import {
  ModelEvidence,
  Specifications,
} from "../../../../catalog/details/specifications";
import Link from "next/link";
import { Braces, ChevronRight, FileText } from "lucide-react";
import { getGetModelUrl } from "../../../../api/catalog";
import { publicApiOrigin } from "../../../../api/endpoints";
import { ApiError } from "../../../../api/request";
import { ScheduledRefresh } from "../../../../catalog/pricing/scheduled-refresh";
import { ModelArticle } from "../../../../catalog/details/model-article";
import { describe, modelPath } from "../../../../catalog/format";
import { CatalogLayout, LimitedPage } from "../../../../catalog/layout";
import {
  listing,
  metadata,
  origin,
  providerCatalog,
} from "../../../../catalog/site";
import { Structured } from "../../../../catalog/structured";

type Props = { params: Promise<{ provider: string; id: string[] }> };

export async function generateMetadata({ params }: Props) {
  const { provider, id } = await params;
  const result = await listing(provider, id.join("/"));
  if (result instanceof ApiError)
    return metadata(
      "Model · AI Model Catalog",
      "Provider pricing and model specifications.",
      modelPath({ provider, upstream_id: id.join("/") }),
    );
  const [model] = result.models;
  return metadata(
    model.name + " · " + model.provider_name + " · AI Model Catalog",
    describe(model),
    modelPath(model),
  );
}

export default async function Page({ params }: Props) {
  const { provider, id } = await params;
  // Next encodes page segments but passes decoded IDs to generateMetadata
  // and route handlers. Decode only here to preserve literal percent signs.
  const upstreamId = id.map(decodeURIComponent).join("/");
  const result = await listing(provider, upstreamId);
  const base = await origin();
  if (result instanceof ApiError)
    return (
      <LimitedPage section="Models" site={base} seconds={result.retryAfter} />
    );
  const {
    models: [model],
    sources,
    metadata: labs,
  } = result;
  const lab = model.canonical_id ? labs?.[model.canonical_id] : undefined;
  const path = modelPath(model);
  const url = base + path;
  const providerPath = "/providers/" + encodeURIComponent(provider);
  const api = publicApiOrigin(base);
  const listings = model.replacements?.length
    ? await providerCatalog(provider)
    : undefined;
  const related =
    listings instanceof ApiError
      ? []
      : (listings?.models.filter((m) =>
          model.replacements?.includes(m.upstream_id),
        ) ?? []);
  return (
    <>
      <Structured
        value={{
          "@type": "WebPage",
          name: model.name,
          description: describe(model),
          url,
          breadcrumb: {
            "@type": "BreadcrumbList",
            itemListElement: [
              {
                "@type": "ListItem",
                position: 1,
                name: "Models",
                item: base + "/",
              },
              {
                "@type": "ListItem",
                position: 2,
                name: model.provider_name,
                item: base + providerPath,
              },
              { "@type": "ListItem", position: 3, name: model.name, item: url },
            ],
          },
          isBasedOn: sources.map((s) => s.url),
          mainEntity: {
            "@type": "SoftwareApplication",
            name: model.name,
            identifier: model.upstream_id,
            provider: { "@type": "Organization", name: model.provider_name },
            applicationCategory: "DeveloperApplication",
          },
        }}
      />
      <CatalogLayout section="Models" site={base} apiOrigin={api} standalone>
        <div className="profile-tools">
          <div className="trail">
            <Link href="/">Models</Link>
            <ChevronRight size={14} />
            <Link href={providerPath}>{model.provider_name}</Link>
          </div>
          <div className="formats">
            <a href={path + ".md"}>
              <FileText size={15} />
              Markdown
            </a>
            <a
              href={
                api +
                getGetModelUrl({
                  provider,
                  upstream_id: model.upstream_id,
                })
              }
              target="_blank"
              rel="noreferrer"
            >
              <Braces size={15} />
              JSON
            </a>
          </div>
        </div>
        {sources.some((s) => s.stale) && (
          <p role="status" className="warning">
            Some source data is cached and may be outdated.
          </p>
        )}
        {model.current_rates?.length && model.valid_until ? (
          <ScheduledRefresh until={model.valid_until} />
        ) : null}
        <ModelArticle
          apiOrigin={api}
          model={model}
          sources={sources}
          models={related}
          description={model.details?.description ?? lab?.description}
          sidebar={
            <Specifications model={model} sources={sources} metadata={lab} />
          }
          extra={<ModelEvidence metadata={lab} />}
        />
      </CatalogLayout>
    </>
  );
}
