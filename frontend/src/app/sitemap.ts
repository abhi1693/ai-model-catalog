import type { MetadataRoute } from "next";
import { getPaths } from "../api/catalog";
import { origin } from "../catalog/site";
import { modelPath } from "../catalog/format";

export default async function sitemap(): Promise<MetadataRoute.Sitemap> {
  const base = await origin();
  const paths = await getPaths();
  const providers = Object.keys(paths);
  return [
    "/",
    "/providers",
    "/deprecations",
    "/changes",
    ...Array.from(providers, (id) => "/providers/" + encodeURIComponent(id)),
    ...providers.flatMap((provider) =>
      paths[provider].map((upstream_id) =>
        modelPath({ provider, upstream_id }),
      ),
    ),
  ].map((path) => ({ url: base + path }));
}
