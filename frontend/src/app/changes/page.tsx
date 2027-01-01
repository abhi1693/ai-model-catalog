import {
  type GetChangesRssParams,
  getGetChangesRssUrl,
  listChanges,
  ListChangesKind,
} from "../../api/catalog";
import { publicApiOrigin } from "../../api/endpoints";
import { ApiError, rateLimit } from "../../api/request";
import { Changes } from "../../catalog/changes/changes";
import { CatalogLayout, LimitedPage } from "../../catalog/layout";
import { metadata, origin, serverOptions } from "../../catalog/site";

export const dynamic = "force-dynamic";
type Props = {
  searchParams: Promise<Record<string, string | string[] | undefined>>;
};

async function selection({
  searchParams,
}: Props): Promise<GetChangesRssParams> {
  const { q, provider, kind, upstream_id, since } = await searchParams;
  return {
    q: typeof q === "string" ? q.slice(0, 256).trim() || undefined : undefined,
    provider: typeof provider === "string" ? provider || undefined : undefined,
    upstream_id:
      typeof upstream_id === "string" ? upstream_id || undefined : undefined,
    since: typeof since === "string" ? since || undefined : undefined,
    kind: Object.values(ListChangesKind).find((key) => key === kind),
  };
}

export async function generateMetadata(props: Props) {
  const meta = await metadata(
    "Catalog changes · AI Model Catalog",
    "Track changes to model prices, capabilities, limits and retirement dates.",
    "/changes",
  );
  const rss =
    publicApiOrigin(await origin()) +
    getGetChangesRssUrl(await selection(props));
  return {
    ...meta,
    alternates: { ...meta.alternates, types: { "application/rss+xml": rss } },
  };
}

export default async function Page(props: Props) {
  const base = await origin();
  const api = publicApiOrigin(base);
  const filters = await selection(props);
  const initial = await listChanges(
    { ...filters, compact: true },
    await serverOptions(),
  ).catch(rateLimit);
  if (initial instanceof ApiError)
    return (
      <LimitedPage section="Changes" site={base} seconds={initial.retryAfter} />
    );
  return (
    <CatalogLayout section="Changes" site={base} apiOrigin={api}>
      <Changes api={api} selection={filters} initial={initial} />
    </CatalogLayout>
  );
}
