import { headers } from "next/headers";
import { notFound } from "next/navigation";
import { cache } from "react";
import type { Metadata } from "next";
import {
  browseCatalog,
  getCatalog,
  getModel,
  getProvider,
} from "../api/catalog";
import { ApiError } from "../api/request";
import { localOrigin } from "./local-origin";

export const firstPage = cache((provider: string, deprecated: boolean) =>
  browseCatalog({
    provider: provider || undefined,
    include: provider ? [provider] : undefined,
    deprecated: deprecated || undefined,
  }),
);
export const snapshot = cache(getCatalog);
export const providerCatalog = cache(async (provider: string) => {
  try {
    return await getProvider(provider);
  } catch (error) {
    if (error instanceof ApiError && error.status === 404) notFound();
    throw error;
  }
});
export const listing = cache(async (provider: string, upstream_id: string) => {
  try {
    return await getModel({ provider, upstream_id });
  } catch (error) {
    if (error instanceof ApiError && error.status === 404) notFound();
    throw error;
  }
});

export async function origin() {
  if (process.env.CATALOG_SITE_URL)
    return new URL(process.env.CATALOG_SITE_URL).origin;
  const incoming = await headers();
  return (
    localOrigin(incoming.get("host"), incoming.get("x-forwarded-proto")) ??
    "http://localhost:3000"
  );
}

export function docsUrl(site: string) {
  const configured = process.env.CATALOG_DOCS_URL;
  if (!configured && !process.env.CATALOG_SITE_URL) {
    const local = new URL("/models/", site);
    local.port = "3100";
    return local.href;
  }
  const url = new URL(configured || "https://docs.wardnai.dev/models/");
  if (
    !["http:", "https:"].includes(url.protocol) ||
    url.username ||
    url.password ||
    url.search ||
    url.hash
  )
    throw new Error(
      "CATALOG_DOCS_URL must be an HTTP(S) URL without credentials, query or fragment",
    );
  if (!url.pathname.endsWith("/")) url.pathname += "/";
  return url.href;
}

export async function metadata(
  title: string,
  description: string,
  path: string,
): Promise<Metadata> {
  const site = await origin();
  const url = site + path;
  const image = {
    url: site + "/catalog-card.png",
    width: 1200,
    height: 630,
    alt: "AI Model Catalog by Wardn AI. Compare model prices, capabilities and retirement dates.",
  };
  return {
    title,
    description,
    alternates: {
      canonical: url,
      types: path.startsWith("/models/")
        ? { "text/markdown": url + ".md" }
        : undefined,
    },
    openGraph: {
      type: "website",
      title,
      description,
      url,
      siteName: "AI Model Catalog",
      images: [image],
    },
    twitter: {
      card: "summary_large_image",
      title,
      description,
      images: [image],
    },
  };
}
