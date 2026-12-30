const configured = process.env.CATALOG_API;
const local = new URL("http://127.0.0.1:8100");
export const serverApi = new URL(
  process.env.CATALOG_INTERNAL_API || configured || local,
).origin;

// The default development server and Docker share the site's public host.
// A configured API on another host keeps its own origin.
export function publicApiOrigin(site: string) {
  if (configured) return new URL(configured).origin;
  const url = new URL(site);
  url.port = local.port;
  return url.origin;
}
