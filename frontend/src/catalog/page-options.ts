import {
  type BrowseCatalogParams,
  BrowseCatalogSort,
  BrowseCatalogStatus,
  type GetChangesRssParams,
  ListChangesKind,
  type ListChangesParams,
} from "../api/catalog";

export type PageProps = {
  searchParams: Promise<Record<string, string | string[] | undefined>>;
};

export async function pageQuery({ searchParams }: PageProps) {
  const result = new URLSearchParams();
  for (const [name, value] of Object.entries(await searchParams)) {
    if (Array.isArray(value))
      value.forEach((item) => result.append(name, item));
    else if (value !== undefined) result.set(name, value);
  }
  return result;
}

function single(params: URLSearchParams, name: string) {
  const values = params.getAll(name);
  return values.length === 1 ? values[0] || undefined : undefined;
}
function positive(params: URLSearchParams, name: string) {
  const value = single(params, name);
  if (!value || !/^[1-9]\d*$/.test(value)) return;
  const number = Number(value);
  return Number.isSafeInteger(number) ? number : undefined;
}

export function browseOptions(
  params: URLSearchParams,
  provider: string,
  directory: boolean,
): BrowseCatalogParams {
  const q = single(params, "q")?.slice(0, 512);
  if (directory) return { q };
  const options: BrowseCatalogParams = {
    q,
    provider: provider || single(params, "provider"),
    status: Object.values(BrowseCatalogStatus).find(
      (key) => key === single(params, "status"),
    ),
    sort: Object.values(BrowseCatalogSort).find(
      (key) => key === single(params, "sort"),
    ),
    offset: positive(params, "offset"),
    min_context: positive(params, "min_context"),
    protocol: single(params, "protocol"),
  };
  if (options.sort && single(params, "descending") === "true")
    options.descending = true;
  for (const name of [
    "capability",
    "type",
    "parameter",
    "input",
    "output",
    "include",
  ] as const) {
    if (name === "include" && provider) continue;
    const values = [...new Set(params.getAll(name).filter(Boolean))];
    if (values.length) options[name] = values;
  }
  for (const name of ["open_weights", "priced"] as const) {
    const value = single(params, name);
    if (value === "true" || value === "false") options[name] = value === "true";
  }
  return options;
}

export function browseRequest(
  filters: BrowseCatalogParams,
  provider: string,
  section: string,
): BrowseCatalogParams {
  if (section === "Providers") return {};
  return {
    ...filters,
    provider: provider || filters.provider,
    include: provider ? [provider] : filters.include,
    deprecated: section === "Deprecations" || undefined,
  };
}

export type Cursor = Pick<ListChangesParams, "before" | "after">;
export function cursor(params: URLSearchParams): Cursor {
  const before = positive(params, "before");
  return before ? { before } : { after: positive(params, "after") };
}

export function changeOptions(
  params: URLSearchParams,
): GetChangesRssParams & Cursor {
  const since = single(params, "since");
  return {
    q: single(params, "q")?.slice(0, 256).trim() || undefined,
    provider: single(params, "provider"),
    upstream_id: single(params, "upstream_id"),
    kind: Object.values(ListChangesKind).find(
      (key) => key === single(params, "kind"),
    ),
    since:
      since &&
      /(?:Z|[+-]\d\d:\d\d)$/i.test(since) &&
      Number.isFinite(Date.parse(since))
        ? since
        : undefined,
    ...cursor(params),
  };
}
