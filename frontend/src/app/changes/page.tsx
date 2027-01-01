import {
  changeOptions,
  type PageProps,
  pageQuery,
} from "../../catalog/page-options";
import "../../catalog/changes/changes.css";
import { getGetChangesRssUrl, listChanges } from "../../api/catalog";
import { publicApiOrigin } from "../../api/endpoints";
import { ApiError, rateLimit } from "../../api/request";
import { Changes } from "../../catalog/changes/changes";
import { CatalogLayout, LimitedPage } from "../../catalog/layout";
import { metadata, origin, serverOptions } from "../../catalog/site";

export const dynamic = "force-dynamic";
export async function generateMetadata(props: PageProps) {
  const meta = await metadata(
    "Catalog changes · AI Model Catalog",
    "Track changes to model prices, capabilities, limits and retirement dates.",
    "/changes",
  );
  const { provider, kind, q, since, upstream_id } = changeOptions(
    await pageQuery(props),
  );
  const rss =
    publicApiOrigin(await origin()) +
    getGetChangesRssUrl({ provider, kind, q, since, upstream_id });
  return {
    ...meta,
    alternates: { ...meta.alternates, types: { "application/rss+xml": rss } },
  };
}

export default async function Page(props: PageProps) {
  const base = await origin();
  const api = publicApiOrigin(base);
  const filters = changeOptions(await pageQuery(props));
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
