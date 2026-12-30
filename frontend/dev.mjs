// Docker only sees its bridge IP. Match the browser's exact origin on each
// request so Next's development assets and HMR work after a DHCP change.
import { createServer } from "node:http";
import next from "next";
import { localOrigin } from "./src/catalog/local-origin.ts";

const port = Number(process.env.PORT ?? 3000);
const hostname = "0.0.0.0";
const app = next({ dev: true, hostname, port });
await app.prepare();
const handle = app.getRequestHandler();

function normalizeDevOrigin(request) {
  const { host, origin } = request.headers;
  if (!origin || !/^\/(?:_next\/|__nextjs)/.test(request.url)) return;
  if (origin === localOrigin(host)) {
    request.headers.origin = "http://localhost:" + port;
  }
}

const server = createServer((request, response) => {
  normalizeDevOrigin(request);
  return handle(request, response);
});
// Next attaches its upgrade listener on the first HTTP request.
server.on("upgrade", normalizeDevOrigin);
server.listen(port, hostname);
