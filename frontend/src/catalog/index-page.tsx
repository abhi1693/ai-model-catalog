import { getGetCatalogUrl, type BrowsePage } from "../api/catalog";
import { publicApiOrigin } from "../api/endpoints";
import { notFound } from "next/navigation";
import { modelPath } from "./format";
import type { Section } from "./layout";
import { Browser } from "./browser";
import { origin, firstPage } from "./site";
import { Structured } from "./structured";

export async function IndexPage({
  section,
  provider = "",
}: {
  section: Section;
  provider?: string;
}) {
  const base = await origin();
  const api = publicApiOrigin(base);
  let initial: BrowsePage | undefined;
  try {
    initial = await firstPage(provider, section === "Deprecations");
  } catch {
    /* The browser retries when the backend is still starting. */
  }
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
      {provider && initial && (
        <Structured
          value={{
            "@type": "CollectionPage",
            name: initial.models[0].provider_name + " models",
            url: base + "/providers/" + encodeURIComponent(provider),
            mainEntity: {
              "@type": "ItemList",
              itemListElement: initial.models.map((m, i) => ({
                "@type": "ListItem",
                position: i + 1,
                url: base + modelPath(m),
                name: m.name,
              })),
            },
          }}
        />
      )}
      <Browser
        apiOrigin={api}
        section={section}
        initial={initial}
        key={section + provider}
        selectedProvider={provider}
      />
    </>
  );
}
