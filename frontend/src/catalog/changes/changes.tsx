"use client";

import { changeOptions, type Cursor } from "../page-options";
import { usePageOptions } from "../use-page-options";
import { changePages } from "./paging";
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
  selection?: GetChangesRssParams & Cursor;
}) {
  const [options, setOptions] = usePageOptions(
    selection,
    changeOptions,
    (next) => getListChangesUrl({ ...next, q: next.q?.trim() || undefined }),
    [
      "q",
      "provider",
      "upstream_id",
      "since",
      "kind",
      "before",
      "after",
      "expanded",
    ],
  );
  const { before, after, q, ...rest } = options;
  const filters = { ...rest, q: q?.trim() || undefined };
  const current = { ...filters, before, after };
  const { data, isError, error, refetch, isFetching } = useListChanges(
    { ...current, compact: true },
    {
      query: {
        placeholderData: options === selection ? initial : undefined,
        retry: false,
        refetchInterval: before || after ? false : 60000,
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
  const { rows, newer, older } = changePages(data, current);
  function change(next: GetChangesRssParams) {
    setOptions(next);
  }
  function paginate(next: Cursor) {
    setOptions({ ...filters, ...next });
    document.querySelector<HTMLElement>(".change-heading h1")?.focus();
  }
  return (
    <div className="change-view">
      <div className="change-heading">
        <h1 tabIndex={-1}>Catalog changes</h1>
        <div className="feed-tools">
          <a
            href={api + getListChangesUrl(current)}
            target="_blank"
            rel="noreferrer"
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
            value={q ?? ""}
            onChange={(value) => {
              const next = value.slice(0, 256);
              setOptions({ ...filters, q: next || undefined }, !!next);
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
          <Activity items={rows} kind={filters.kind} icons={icons} />
        </div>
      )}
      {(newer || older) && (
        <div className="change-pages">
          {newer && (
            <Button onClick={() => paginate(newer)}>
              <ChevronLeft size={15} aria-hidden />
              Newer changes
            </Button>
          )}
          {older && (
            <Button onClick={() => paginate(older)}>
              Older changes
              <ChevronRight size={15} aria-hidden />
            </Button>
          )}
        </div>
      )}
    </div>
  );
}
