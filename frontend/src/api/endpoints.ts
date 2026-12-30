const configured = process.env.CATALOG_API;
const endpoint = new URL(configured || "http://127.0.0.1:8100");
export const serverApi = endpoint.origin;

// The default development server and Docker share the site's public host.
// A configured API on another host keeps its own origin.
export function publicApiOrigin(site: string) {
  if (configured && endpoint.hostname !== "backend") return serverApi;
  const url = new URL(site);
  url.port = endpoint.port;
  return url.origin;
}
