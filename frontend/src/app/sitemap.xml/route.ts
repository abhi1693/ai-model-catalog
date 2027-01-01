import { getPaths } from "../../api/catalog";
import { modelPath } from "../../catalog/format";
import { downloadFailure, origin, serverOptions } from "../../catalog/site";

// A metadata sitemap can only return a list. Crawlers also need the API's
// status and Retry-After when the catalog cannot serve the full list.
export async function GET() {
  const base = await origin();
  const paths = await getPaths(await serverOptions()).catch(downloadFailure);
  if (paths instanceof Response) return paths;
  const providers = Object.keys(paths);
  const urls = [
    "/",
    "/providers",
    "/deprecations",
    "/changes",
    "/legal/terms",
    "/legal/privacy",
    "/legal/cookies",
    ...Array.from(providers, (id) => "/providers/" + encodeURIComponent(id)),
    ...providers.flatMap((provider) =>
      paths[provider].map((upstream_id) =>
        modelPath({ provider, upstream_id }),
      ),
    ),
  ].map((path) => {
    const url = (base + path)
      .replaceAll("&", "&amp;")
      .replaceAll("'", "&apos;");
    return `<url><loc>${url}</loc></url>`;
  });
  return new Response(
    [
      '<?xml version="1.0" encoding="UTF-8"?>',
      '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">',
      ...urls,
      "</urlset>",
    ].join("\n"),
    {
      headers: {
        "Content-Type": "application/xml",
        "Cache-Control": "public, max-age=0, must-revalidate",
      },
    },
  );
}
