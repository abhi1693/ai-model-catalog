"use client";
import {
  ProviderDirectory,
  ProviderProfile,
  ProviderProfileSkeleton,
} from "./providers";
import { ChevronLeft } from "lucide-react";
import Link from "next/link";
import { useState } from "react";

import {
  useBrowseCatalog,
  type BrowsePage,
  type BrowseCatalogParams,
} from "../api/catalog";
import { Models } from "./models";

import { SiteHeader, type Section } from "./header";

export function Browser({
  apiOrigin,
  section,
  initial,
  selectedProvider,
}: {
  apiOrigin: string;
  section: Section;
  initial?: BrowsePage;
  selectedProvider: string;
}) {
  const [filters, setFilters] = useState<BrowseCatalogParams>({
    provider: selectedProvider || undefined,
  });
  const params = {
    ...filters,
    include: selectedProvider ? [selectedProvider] : filters.include,
    deprecated: section === "Deprecations" || undefined,
  };
  const firstPage = Object.entries(filters).every(([key, value]) =>
    key === "provider"
      ? (value ?? "") === selectedProvider
      : value === undefined,
  );
  const scoped = !!selectedProvider;
  const preview = firstPage ? initial : undefined;
  const {
    data: latest,
    isError: error,
    refetch,
    isPlaceholderData,
  } = useBrowseCatalog(params, { query: { placeholderData: preview } });
  const data = latest ?? preview;
  const loading = (isPlaceholderData || !latest) && !error;
  const facets = data ?? initial;
  const providers = facets?.providers ?? [];
  const stale = facets?.sources.filter((s) => s.stale) ?? [];
  const checked = facets?.sources
    .flatMap((s) => (s.checked_at ? [s.checked_at] : []))
    .sort()
    .at(0);
  return (
    <>
      <SiteHeader
        apiOrigin={apiOrigin}
        section={scoped ? "Providers" : section}
      />
      <main className="wrap">
        <div className={scoped ? "title profile-title" : "title"}>
          {scoped ? (
            <Link className="back" href="/providers">
              <ChevronLeft size={16} />
              All providers
            </Link>
          ) : (
            <h1>{section}</h1>
          )}
          {checked ? (
            <span className="fresh">
              {stale.length ? "Cached data" : "Checked"}{" "}
              {new Date(checked).toLocaleTimeString("en-US", {
                timeZone: "UTC",
                hour: "2-digit",
                minute: "2-digit",
                hourCycle: "h23",
              })}{" "}
              UTC
            </span>
          ) : (
            loading && <span className="fresh placeholder" />
          )}
        </div>
        {scoped &&
          (facets?.overview ? (
            <ProviderProfile
              apiOrigin={apiOrigin}
              info={facets.overview}
              filters={filters}
              change={setFilters}
            />
          ) : (
            loading && <ProviderProfileSkeleton />
          ))}
        {error ? (
          <div className="notice" role="alert">
            Catalog unavailable.{data ? " Showing previous results." : ""}
            <button onClick={() => void refetch()}>Retry</button>
          </div>
        ) : null}
        {stale.length > 0 && (
          <p role="status" className="warning">
            Could not refresh {stale.map((s) => s.name).join(", ")}. Some data
            may be outdated or missing.
          </p>
        )}
        {section === "Providers" ? (
          <ProviderDirectory providers={providers} loading={loading} />
        ) : (
          <Models
            scoped={scoped}
            loading={loading}
            catalog={data}
            facets={facets}
            filters={filters}
            change={setFilters}
          />
        )}
      </main>
    </>
  );
}
