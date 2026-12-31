import assert from "node:assert/strict";
import os from "node:os";
import test, { afterEach, beforeEach } from "node:test";
import {
  type Catalog,
  type Error as CatalogError,
  type ChangePage,
  getChangesRss,
  getGetChangesRssUrl,
  getProvider,
  listChanges,
} from "../../src/api/catalog";
import { ApiError } from "../../src/api/request";
import { localOrigin } from "../../src/catalog/local-origin";

const page: ChangePage = {
  items: [],
  providers: [],
  latest_id: 0,
  has_more: false,
  first_observed_at: null,
  last_price_change: null,
};

const { CATALOG_LOG_LEVEL, CATALOG_LOG_FORMAT } = process.env;
beforeEach(() => {
  process.env.CATALOG_LOG_LEVEL = "INFO";
  process.env.CATALOG_LOG_FORMAT = "json";
});
afterEach(() => {
  for (const [key, value] of Object.entries({
    CATALOG_LOG_LEVEL,
    CATALOG_LOG_FORMAT,
  })) {
    if (value === undefined) delete process.env[key];
    else process.env[key] = value;
  }
});

void test("development origins are restricted to assigned IPv4 addresses", async (context) => {
  const local = { internal: true, mac: "00:00:00:00:00:00", cidr: null };
  context.mock.method(
    os,
    "networkInterfaces",
    (): ReturnType<typeof os.networkInterfaces> => ({
      unavailable: undefined,
      lo: [
        {
          ...local,
          family: "IPv4",
          address: "127.0.0.1",
          netmask: "255.0.0.0",
        },
        {
          ...local,
          family: "IPv6",
          address: "::1",
          netmask: "ffff:ffff:ffff:ffff:ffff:ffff:ffff:ffff",
          scopeid: 0,
        },
      ],
    }),
  );
  const { default: config } = await import("../../next.config");
  assert.deepEqual(config.allowedDevOrigins, ["127.0.0.1"]);
  for (const host of [
    "172.15.255.255",
    "172.32.0.0",
    "192.167.1.1",
    "11.0.0.1",
    "127.0.0.1:65536",
    "10.1.1.1.example.org",
    "",
    null,
    undefined,
  ]) {
    assert.equal(localOrigin(host), undefined);
  }
  for (const host of [
    "localhost",
    "127.0.0.1:3000",
    "10.0.0.1",
    "172.31.0.1",
    "192.168.0.1:65535",
  ]) {
    assert.equal(localOrigin(host, "https"), "https://" + host);
    assert.equal(localOrigin(host), "http://" + host);
  }
});

void test("the generated clients preserve RSS, JSON and a declared error response", async (context) => {
  const filters = { provider: "example", upstream_id: "org/name" };
  const xml =
    '<rss version="2.0"><channel><title>Updates</title></channel></rss>';
  const error: CatalogError = { detail: "Change history unavailable" };
  const responses = [
    new Response(xml, {
      headers: { "content-type": "application/rss+xml; charset=utf-8" },
    }),
    Response.json(page),
    Response.json(error, { status: 503 }),
  ];
  const requests: Request[] = [];
  context.mock.method(globalThis, "fetch", (url: string, init: RequestInit) => {
    requests.push(new Request(url, init));
    return Promise.resolve(responses.shift());
  });
  const controller = new AbortController();
  assert.equal(
    await getChangesRss(filters, { signal: controller.signal }),
    xml,
  );
  assert.ok(requests[0].url.endsWith(getGetChangesRssUrl(filters)));
  assert.equal(requests[0].method, "GET");
  controller.abort();
  assert.equal(requests[0].signal.aborted, true);
  assert.deepEqual(await listChanges(filters), page);
  await assert.rejects(
    getChangesRss(filters),
    (err: unknown) => err instanceof ApiError && err.status === 503,
  );
});

void test("the web console correlates requests without logging user input", async (context) => {
  const id = "a".repeat(32);
  const info = context.mock.method(console, "info", () => {});
  const warn = context.mock.method(console, "warn", () => {});
  const error = context.mock.method(console, "error", () => {});
  const filters = { provider: "private-provider", upstream_id: "private-id" };
  const responses = [
    Response.json(
      { ...page, providers: ["private-result"] } satisfies ChangePage,
      { headers: { "x-request-id": id } },
    ),
    Response.json({ detail: "private-detail" } satisfies CatalogError, {
      status: 404,
      headers: { "x-request-id": "private-spoof" },
    }),
    Response.json({ detail: "private-detail" } satisfies CatalogError, {
      status: 503,
    }),
    new Response("private-invalid"),
  ];
  context.mock.method(globalThis, "fetch", async () => {
    const response = responses.shift();
    if (!response) throw new Error("private-connection");
    return response;
  });
  await listChanges(filters);
  await assert.rejects(getProvider("private-provider"), ApiError);
  await assert.rejects(listChanges(filters), ApiError);
  await assert.rejects(listChanges(filters), SyntaxError);
  await assert.rejects(listChanges(filters), /private-connection/);
  const entries = [
    ...info.mock.calls,
    ...warn.mock.calls,
    ...error.mock.calls,
  ].map(({ arguments: args }) => String(args[0]));
  assert.equal(entries.length, 5);
  assert.doesNotMatch(entries.join(""), /private-/);
  assert.match(entries[0], /"service":"frontend"/);
  assert.match(entries[0], /"runtime":"server"/);
  assert.match(entries[0], /"route":"\/v1\/changes"/);
  assert.match(entries[0], /"duration_ms":\d/);
  assert.ok(entries[0].includes(id));
  assert.match(entries[1], /"route":"\/v1\/providers\/\{provider\}.json"/);
  assert.match(entries[1], /"status":404/);
  assert.match(entries[2], /"status":503/);
  assert.match(entries[3], /"outcome":"decode_error"/);
  assert.match(entries[4], /"outcome":"network_error"/);
});

void test("console thresholds distinguish aborted requests from timeouts", async (context) => {
  const info = context.mock.method(console, "info", () => {});
  const debug = context.mock.method(console, "debug", () => {});
  const error = context.mock.method(console, "error", () => {});
  process.env.CATALOG_LOG_LEVEL = "error";
  context.mock.method(
    globalThis,
    "fetch",
    async (_url: string, options: RequestInit) => {
      options.signal?.throwIfAborted();
      return Response.json(page);
    },
  );
  await listChanges();
  await assert.rejects(listChanges({}, { signal: AbortSignal.abort() }));
  assert.equal(
    debug.mock.calls.length + info.mock.calls.length + error.mock.calls.length,
    0,
  );
  process.env.CATALOG_LOG_LEVEL = "DEBUG";
  await assert.rejects(listChanges({}, { signal: AbortSignal.abort() }));
  assert.match(
    String(debug.mock.calls[0]?.arguments[0]),
    /"outcome":"cancelled"/,
  );
  await assert.rejects(
    listChanges(
      {},
      {
        signal: AbortSignal.abort(new DOMException("private", "TimeoutError")),
      },
    ),
  );
  assert.match(
    String(error.mock.calls[0]?.arguments[0]),
    /"outcome":"timeout"/,
  );
  assert.doesNotMatch(String(error.mock.calls[0]?.arguments[0]), /private/);
});

void test("handled timeouts keep their severity without opening the Next development overlay", async (context) => {
  const warn = context.mock.method(console, "warn", () => {});
  const error = context.mock.method(console, "error", () => {});
  const previous = process.env.NODE_ENV;
  context.after(() => {
    if (previous === undefined) Reflect.deleteProperty(process.env, "NODE_ENV");
    else Object.assign(process.env, { NODE_ENV: previous });
  });
  Object.assign(process.env, {
    NODE_ENV: "development",
    CATALOG_LOG_LEVEL: "ERROR",
  });
  context.mock.method(
    globalThis,
    "fetch",
    async (_url: string, options: RequestInit) => {
      options.signal?.throwIfAborted();
      return Response.json(page);
    },
  );
  const timeout = AbortSignal.abort(
    new DOMException("private", "TimeoutError"),
  );
  await assert.rejects(listChanges({}, { signal: timeout }), {
    name: "TimeoutError",
  });
  assert.equal(error.mock.calls.length, 0);
  const message = String(warn.mock.calls[0]?.arguments[0]);
  assert.match(message, /"level":"ERROR"/);
  assert.match(message, /"outcome":"timeout"/);
  assert.doesNotMatch(message, /private/);
});

void test("plain web logs contain the same safe fields as JSON", async (context) => {
  const info = context.mock.method(console, "info", () => {});
  process.env.CATALOG_LOG_FORMAT = "PLAIN";
  context.mock.method(globalThis, "fetch", async () =>
    Response.json({ models: [], sources: [] } satisfies Catalog, {
      headers: { "x-request-id": "b".repeat(32) },
    }),
  );
  await getProvider("private-provider");
  const entry = String(info.mock.calls[0]?.arguments[0]);
  assert.match(entry, / INFO frontend api.request /);
  assert.match(entry, /runtime=server/);
  assert.match(entry, /route=\/v1\/providers\/\{provider\}\.json/);
  assert.match(entry, /status=200/);
  assert.match(entry, /request_id=b{32}/);
  assert.doesNotMatch(entry, /private-/);
});
