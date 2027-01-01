import { isIP, isIPv6 } from "node:net";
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
import { ApiError, rateLimit } from "../api/request";
import { localOrigin } from "./local-origin";

// Only an authenticated ingress may supply the selected address headers.
// Never copy a forwarding chain or cookies from the incoming request.
export async function serverOptions(): Promise<RequestInit | undefined> {
  const mode = process.env.CATALOG_FORWARD_CLIENT_IP;
  if (
    !process.env.CATALOG_INTERNAL_API ||
    (mode !== "true" && mode !== "cloudflare")
  )
    return;
  const incoming = await headers();
  const cloudflare = mode === "cloudflare";
  const ip = incoming.get(cloudflare ? "cf-connecting-ip" : "x-real-ip");
  if (!ip || ip.includes("%") || !isIP(ip)) return;
  const forwarded = new Headers();
  forwarded.set(cloudflare ? "CF-Connecting-IP" : "X-Forwarded-For", ip);
  const original = incoming.get("cf-connecting-ipv6");
  if (cloudflare && original && !original.includes("%") && isIPv6(original))
    forwarded.set("CF-Connecting-IPv6", original);
  const country = incoming.get("cf-ipcountry");
  if (cloudflare && country && /^(?:[A-Z]{2}|T1)$/.test(country))
    forwarded.set("CF-IPCountry", country);
  return { headers: forwarded, redirect: "error" };
}

export function downloadFailure(error: unknown) {
  const limited = rateLimit(error);
  if (!limited) return new Response("Catalog unavailable", { status: 503 });
  const headers = new Headers({ "Cache-Control": "no-store" });
  if (limited.retryAfter)
    headers.set("Retry-After", String(limited.retryAfter));
  return new Response("Too many requests", { status: 429, headers });
}

function lookupFailure(error: unknown) {
  if (error instanceof ApiError && error.status === 404) notFound();
  const limited = rateLimit(error);
  if (limited) return limited;
  throw error;
}

export const firstPage = cache(async (provider: string, deprecated: boolean) =>
  browseCatalog(
    {
      provider: provider || undefined,
      include: provider ? [provider] : undefined,
      deprecated: deprecated || undefined,
    },
    await serverOptions(),
  ).catch(lookupFailure),
);
export const snapshot = cache(async () =>
  getCatalog(undefined, await serverOptions()),
);
export const providerCatalog = cache(async (provider: string) =>
  getProvider(provider, undefined, await serverOptions()).catch(lookupFailure),
);
export const listing = cache(async (provider: string, upstream_id: string) =>
  getModel({ provider, upstream_id }, await serverOptions()).catch(
    lookupFailure,
  ),
);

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
