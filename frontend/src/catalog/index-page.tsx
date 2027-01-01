import { getGetCatalogUrl } from "../api/catalog";
import { publicApiOrigin } from "../api/endpoints";
import { ApiError } from "../api/request";
import { notFound } from "next/navigation";
import { modelPath } from "./format";
import { CatalogLayout, LimitedPage, type Section } from "./layout";
import { Browser } from "./browser";
import { firstPage, origin } from "./site";
import { collection, Structured } from "./structured";

export async function IndexPage({
  section,
  provider = "",
}: {
  section: Section;
  provider?: string;
}) {
  const base = await origin();
  const api = publicApiOrigin(base);
  // The browser can retry while the backend starts. Respect explicit waits.
  const initial = await firstPage(provider, section === "Deprecations").catch(
    () => undefined,
  );
  if (initial instanceof ApiError)
    return (
      <LimitedPage
        site={base}
        section={provider ? "Providers" : section}
        seconds={initial.retryAfter}
      />
    );
  if (provider && initial && !initial.models.length) notFound();
  return (
    <>
      {section === "Models" && !provider && (
        <Structured
          value={{
            "@type": "Dataset",
            name: "AI Model Catalog",
            description:
              "Public model listings with per-provider token prices, supported parameters, capabilities, limits and retirement notices.",
            url: base + "/",
            distribution: {
              "@type": "DataDownload",
              encodingFormat: "application/json",
              contentUrl: api + getGetCatalogUrl(),
            },
            isBasedOn: initial?.sources.map((s) => s.url),
          }}
        />
      )}
      {initial && section === "Providers" && (
        <Structured
          value={collection(
            "AI providers",
            base + "/providers",
            initial.providers.map(({ id, name }) => ({
              name,
              url: base + "/providers/" + encodeURIComponent(id),
            })),
          )}
        />
      )}
      {initial && (provider || section === "Deprecations") && (
        <Structured
          value={collection(
            provider
              ? initial.models[0].provider_name + " models"
              : "Model deprecations",
            provider
              ? base + "/providers/" + encodeURIComponent(provider)
              : base + "/deprecations",
            initial.models.map((model) => ({
              name: model.name,
              url: base + modelPath(model),
            })),
            initial.total,
          )}
        />
      )}
      <CatalogLayout
        site={base}
        apiOrigin={api}
        section={provider ? "Providers" : section}
      >
        <Browser
          apiOrigin={api}
          section={section}
          initial={initial}
          key={section + provider}
          selectedProvider={provider}
        />
      </CatalogLayout>
    </>
  );
}
