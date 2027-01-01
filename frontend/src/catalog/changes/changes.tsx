"use client";

import { useState } from "react";
import {
  Braces,
  Building2,
  ChevronLeft,
  ChevronRight,
  ListFilter,
  Rss,
  X,
} from "lucide-react";
import {
  type ChangePage,
  type GetChangesRssParams,
  getGetChangesRssUrl,
  getListChangesUrl,
  ListChangesKind,
  useListChanges,
} from "../../api/catalog";
import { Button } from "../../ui/atoms/button";
import { CopyField } from "../../ui/molecules/copy-field";
import { Picker } from "../../ui/molecules/picker";
import { CatalogRetry } from "../catalog-retry";
import { SearchField } from "../../ui/molecules/search-field";
import { ProviderIcon } from "../providers/provider-icon";
import { Activity, timestamp, types } from "./activity";

export function Changes({
  api,
  initial,
  selection = {},
}: {
  api: string;
  initial?: ChangePage;
  selection?: GetChangesRssParams;
}) {
  const [filters, setFilters] = useState(selection);
  const [search, setSearch] = useState(selection.q ?? "");
  const [pages, setPages] = useState<number[]>([]);
  const before = pages.at(-1);
  const current = { ...filters, before };
  const { data, isError, error, refetch, isFetching } = useListChanges(
    { ...current, compact: true },
    {
      query: {
        placeholderData: filters === selection && !before ? initial : undefined,
        retry: false,
        refetchInterval: pages.length ? false : 60000,
      },
    },
  );
  const icons = (data ?? initial)?.provider_icons;
  const providers = [
    ...new Set([
      ...(data?.providers ?? initial?.providers ?? []),
      ...(filters.provider ? [filters.provider] : []),
    ]),
  ];
  const rss = api + getGetChangesRssUrl(filters);
  const filtered = Object.values(filters).some(Boolean);
  function change(next: GetChangesRssParams) {
    setPages([]);
    setFilters(next);
    const query = new URL(getListChangesUrl(next), window.location.origin)
      .search;
    window.history.replaceState(null, "", "/changes" + query);
  }
  function paginate(next: number[]) {
    setPages(next);
    document.querySelector<HTMLElement>(".change-heading h1")?.focus();
  }
  return (
    <div className="change-view">
      <div className="change-heading">
        <h1 tabIndex={-1}>Catalog changes</h1>
        <div className="feed-tools">
          <a
            href={api + getListChangesUrl(current)}
            aria-label="Changes JSON"
            title="Changes JSON"
          >
            <Braces size={16} aria-hidden />
            <span>JSON</span>
          </a>
          <div className="rss-links">
            <a
              href={rss}
              title="RSS feed for these filters"
              type="application/rss+xml"
            >
              <Rss size={16} aria-hidden />
              RSS feed
            </a>
            <CopyField value={rss} subject="RSS feed URL" />
          </div>
        </div>
      </div>
      <fieldset aria-label="Change filters" className="change-form">
        <div className="change-filters">
          <SearchField
            label="Search models or providers"
            value={search}
            onChange={(value) => {
              const next = value.slice(0, 256);
              setSearch(next);
              change({ ...filters, q: next.trim() || undefined });
            }}
          />
          <Picker
            name="Provider"
            icon={Building2}
            value={filters.provider ?? ""}
            choose={(provider) =>
              change({ ...filters, provider: provider || undefined })
            }
            options={[
              ["", "All providers"],
              ...providers.map((id): [string, string] => [id, id]),
            ]}
            renderIcon={(id) =>
              id ? <ProviderIcon id={id} iconKey={icons?.[id]} /> : null
            }
            search={{ label: "Search providers", empty: "No providers found" }}
          />
          <Picker
            name="Change type"
            icon={ListFilter}
            value={filters.kind ?? ""}
            choose={(kind) => change({ ...filters, kind: kind || undefined })}
            options={[
              ["", "All changes"],
              ...Object.values(ListChangesKind).map(
                (key): [typeof key, string] => [key, types[key].name],
              ),
            ]}
          />
          {filtered && (
            <Button
              className="filter-clear"
              onClick={() => {
                setSearch("");
                change({});
              }}
            >
              <X size={14} aria-hidden />
              Clear filters
            </Button>
          )}
        </div>
        {(filters.upstream_id || filters.since) && (
          <div className="change-scope">
            {filters.upstream_id && (
              <Button
                aria-label={"Remove model filter " + filters.upstream_id}
                onClick={() => change({ ...filters, upstream_id: undefined })}
              >
                Model {filters.upstream_id} <X size={13} aria-hidden />
              </Button>
            )}
            {filters.since && (
              <Button
                aria-label="Remove start date"
                onClick={() => change({ ...filters, since: undefined })}
              >
                Since {timestamp(filters.since)} <X size={13} aria-hidden />
              </Button>
            )}
          </div>
        )}
      </fieldset>
      {isError ? (
        <CatalogRetry error={error} retry={() => void refetch()}>
          Could not load changes.
        </CatalogRetry>
      ) : !data ? (
        <p role="status" className="change-message">
          Loading changes…
        </p>
      ) : !data.items.length ? (
        <div className="notice" role="status">
          {filtered
            ? "No changes match these filters."
            : "No changes observed since the first refresh."}
        </div>
      ) : (
        <div aria-busy={isFetching}>
          <Activity items={data.items} kind={filters.kind} icons={icons} />
        </div>
      )}
      {(!!pages.length || data?.has_more) && (
        <div className="change-pages">
          {!!pages.length && (
            <Button onClick={() => paginate(pages.slice(0, -1))}>
              <ChevronLeft size={15} aria-hidden />
              Newer changes
            </Button>
          )}
          {data?.has_more && (
            <Button
              onClick={() =>
                paginate([...pages, data.items[data.items.length - 1].id])
              }
            >
              Older changes
              <ChevronRight size={15} aria-hidden />
            </Button>
          )}
        </div>
      )}
    </div>
  );
}
