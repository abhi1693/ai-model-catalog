import assert from "node:assert/strict";
import os from "node:os";
import test, { afterEach, beforeEach } from "node:test";
import { renderToStaticMarkup } from "react-dom/server";
import {
  type Catalog,
  type Error as CatalogError,
  type ChangePage,
  getChangesRss,
  getGetChangesRssUrl,
  type GetPaths200,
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

const {
  CATALOG_LOG_LEVEL,
  CATALOG_LOG_FORMAT,
  CATALOG_LOG_FIELDS,
  CATALOG_LOG_OMIT_FIELDS,
} = process.env;
beforeEach(() => {
  process.env.CATALOG_LOG_LEVEL = "INFO";
  process.env.CATALOG_LOG_FORMAT = "json";
  delete process.env.CATALOG_LOG_FIELDS;
  delete process.env.CATALOG_LOG_OMIT_FIELDS;
});
afterEach(() => {
  for (const [key, value] of Object.entries({
    CATALOG_LOG_LEVEL,
    CATALOG_LOG_FORMAT,
    CATALOG_LOG_FIELDS,
    CATALOG_LOG_OMIT_FIELDS,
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

void test("development request logs stay on the server without React console replay", async (context) => {
  const stdout = context.mock.method(process.stdout, "write", () => true);
  const stderr = context.mock.method(process.stderr, "write", () => true);
  const info = context.mock.method(console, "info", () => {});
  const warn = context.mock.method(console, "warn", () => {});
  const error = context.mock.method(console, "error", () => {});
  const previous = process.env.NODE_ENV;
  context.after(() => {
    if (previous === undefined) Reflect.deleteProperty(process.env, "NODE_ENV");
    else Object.assign(process.env, { NODE_ENV: previous });
  });
  Object.assign(process.env, {
    NODE_ENV: "development",
  });
  context.mock.method(
    globalThis,
    "fetch",
    async (_url: string, options: RequestInit) => {
      options.signal?.throwIfAborted();
      return Response.json(page);
    },
  );
  await listChanges();
  assert.equal(info.mock.calls.length, 0);
  assert.match(String(stdout.mock.calls[0]?.arguments[0]), /"level":"INFO"/);
  const timeout = AbortSignal.abort(
    new DOMException("private", "TimeoutError"),
  );
  await assert.rejects(listChanges({}, { signal: timeout }), {
    name: "TimeoutError",
  });
  assert.equal(error.mock.calls.length, 0);
  assert.equal(warn.mock.calls.length, 0);
  const message = String(stderr.mock.calls[0]?.arguments[0]);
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

void test("the generated client reports the advertised wait for a 429 only", async (context) => {
  const error: CatalogError = { detail: "Too many requests" };
  for (const [status, value, expected] of [
    [429, "7", 7],
    [429, "0", undefined],
    [429, "private-value", undefined],
    [429, "1.5", undefined],
    [503, "7", undefined],
  ] as const) {
    const fetch = context.mock.method(globalThis, "fetch", async () =>
      Response.json(error, { status, headers: { "Retry-After": value } }),
    );
    await assert.rejects(listChanges(), (err: unknown) => {
      assert.ok(err instanceof ApiError);
      assert.equal(err.status, status);
      assert.equal(err.retryAfter, expected);
      assert.doesNotMatch(err.message, /private-/);
      return true;
    });
    fetch.mock.restore();
  }
});

void test("Markdown, the bulk export and the sitemap pass on throttling without caching it", async (context) => {
  const { GET: model } =
    await import("../../src/app/markdown/[provider]/[...id]/route");
  const { GET: bulk } = await import("../../src/app/llms-full.txt/route");
  const { GET: sitemap } = await import("../../src/app/sitemap.xml/route");
  const old = process.env.CATALOG_SITE_URL;
  process.env.CATALOG_SITE_URL = "https://example.org";
  context.after(() => {
    if (old === undefined) delete process.env.CATALOG_SITE_URL;
    else process.env.CATALOG_SITE_URL = old;
  });
  context.mock.method(globalThis, "fetch", async () =>
    Response.json({ detail: "Too many requests" } satisfies CatalogError, {
      status: 429,
      headers: { "Retry-After": "5" },
    }),
  );
  const response = await model(
    new Request("https://example.org/models/a/b.md"),
    {
      params: Promise.resolve({ provider: "a", id: ["b"] }),
    },
  );
  for (const result of [response, await bulk(), await sitemap()]) {
    assert.equal(result.status, 429);
    assert.equal(result.headers.get("retry-after"), "5");
    assert.equal(result.headers.get("cache-control"), "no-store");
  }
});

void test("a limited server render offers a wait instead of a broken model or an immediate client retry", async (context) => {
  const model = await import("../../src/app/models/[provider]/[...id]/page");
  const provider = await import("../../src/app/providers/[provider]/page");
  const changes = await import("../../src/app/changes/page");
  const { IndexPage } = await import("../../src/catalog/index-page");
  const { default: nextHeaders } = await import("next/headers.js");
  context.mock.method(nextHeaders, "headers", async () => new Headers());
  const params = Promise.resolve({ provider: "example", id: ["one"] });
  const props = { params, searchParams: Promise.resolve({ panel: "history" }) };
  context.mock.method(globalThis, "fetch", async () =>
    Response.json({ detail: "Too many requests" } satisfies CatalogError, {
      status: 429,
      headers: { "Retry-After": "7" },
    }),
  );
  for (const page of [model, provider]) {
    const meta = await page.generateMetadata(props);
    assert.equal(
      meta.alternates?.canonical,
      "http://localhost:3000" +
        (page === model ? "/models/example/one" : "/providers/example"),
    );
  }
  for (const content of [
    await model.default(props),
    await IndexPage({ section: "Models", provider: "example" }),
    await IndexPage({ section: "Models" }),
    await changes.default({ searchParams: Promise.resolve({ q: "test" }) }),
  ]) {
    const html = renderToStaticMarkup(content);
    assert.match(html, /<meta name="robots" content="noindex"/);
    assert.match(html, /Too many requests/);
    assert.match(html, /Try again in 7 seconds/);
  }
});

void test("server lookups distinguish an outage from a rate limit", async (context) => {
  const { listing } = await import("../../src/catalog/site");
  const { GET: sitemap } = await import("../../src/app/sitemap.xml/route");
  const { default: nextHeaders } = await import("next/headers.js");
  context.mock.method(nextHeaders, "headers", async () => new Headers());
  context.mock.method(globalThis, "fetch", async () =>
    Response.json({ detail: "Catalog unavailable" } satisfies CatalogError, {
      status: 503,
      headers: { "Retry-After": "10" },
    }),
  );
  await assert.rejects(
    listing("example", "one"),
    (error: unknown) => error instanceof ApiError && error.status === 503,
  );
  const result = await sitemap();
  assert.equal(result.status, 503);
  assert.equal(result.headers.has("retry-after"), false);
  assert.equal(await result.text(), "Catalog unavailable");
});

void test("the sitemap keeps reserved characters in model IDs inside a single URL", async (context) => {
  const { GET: sitemap } = await import("../../src/app/sitemap.xml/route");
  const { default: nextHeaders } = await import("next/headers.js");
  context.mock.method(nextHeaders, "headers", async () => new Headers());
  context.mock.method(globalThis, "fetch", async () =>
    Response.json({ "a&b": ["it's/<x>#?"] } satisfies GetPaths200),
  );
  const result = await sitemap();
  assert.equal(result.status, 200);
  assert.match(
    await result.text(),
    /\/models\/a%26b\/it&apos;s\/%3Cx%3E%23%3F<\/loc>/,
  );
});

void test("server lookups forward a single proxy-verified IP only on the private API route", async (context) => {
  const { listing } = await import("../../src/catalog/site");
  const { default: nextHeaders } = await import("next/headers.js");
  const incoming = new Headers({
    "X-Forwarded-For": "198.51.100.1, 192.0.2.2",
    "X-Real-IP": "203.0.113.7",
    "CF-Connecting-IP": "240.0.0.7",
    "CF-Connecting-IPv6": "2001:db8::7",
    "CF-IPCountry": "IN",
    Cookie: "private-cookie",
  });
  context.mock.method(nextHeaders, "headers", async () => incoming);
  const requests: Headers[] = [];
  context.mock.method(
    globalThis,
    "fetch",
    async (_url: string, init: RequestInit) => {
      requests.push(new Headers(init.headers));
      return Response.json({ models: [], sources: [] } satisfies Catalog);
    },
  );
  const saved = {
    CATALOG_INTERNAL_API: process.env.CATALOG_INTERNAL_API,
    CATALOG_FORWARD_CLIENT_IP: process.env.CATALOG_FORWARD_CLIENT_IP,
  };
  context.after(() => {
    for (const [key, value] of Object.entries(saved)) {
      if (value === undefined) delete process.env[key];
      else process.env[key] = value;
    }
  });

  delete process.env.CATALOG_FORWARD_CLIENT_IP;
  process.env.CATALOG_INTERNAL_API = "http://backend:8100";
  await listing("a", "disabled");
  process.env.CATALOG_FORWARD_CLIENT_IP = "true";
  await listing("a", "trusted");
  incoming.set("X-Real-IP", "203.0.113.7, 192.0.2.4");
  await listing("a", "ambiguous");
  incoming.set("X-Real-IP", "2001:db8::1");
  await listing("a", "ipv6");
  process.env.CATALOG_FORWARD_CLIENT_IP = "cloudflare";
  await listing("a", "cloudflare");
  incoming.append("CF-Connecting-IP", "192.0.2.8");
  await listing("a", "duplicate");
  incoming.set("CF-Connecting-IP", "203.0.113.2");
  delete process.env.CATALOG_INTERNAL_API;
  await listing("a", "public");
  assert.deepEqual(
    requests.map((h) => h.get("X-Forwarded-For")),
    [null, "203.0.113.7", null, "2001:db8::1", null, null, null],
  );
  assert.deepEqual(
    requests.map((h) => h.get("CF-Connecting-IP")),
    [null, null, null, null, "240.0.0.7", null, null],
  );
  assert.deepEqual(
    requests.map((h) => h.get("CF-Connecting-IPv6")),
    [null, null, null, null, "2001:db8::7", null, null],
  );
  assert.deepEqual(
    requests.map((h) => h.get("CF-IPCountry")),
    [null, null, null, null, "IN", null, null],
  );
  assert.ok(requests.every((h) => !h.has("cookie") && !h.has("X-Real-IP")));
});

void test("server logs can omit IDs or select safe fields without changing request headers", async (context) => {
  const info = context.mock.method(console, "info", () => {});
  const response = () =>
    Response.json({ models: [], sources: [] } satisfies Catalog, {
      headers: { "x-request-id": "c".repeat(32) },
    });
  context.mock.method(globalThis, "fetch", async () => response());
  process.env.CATALOG_LOG_OMIT_FIELDS = " request_id, runtime";
  await getProvider("private-provider");
  const first = String(info.mock.calls[0]?.arguments[0]);
  assert.match(first, /"event":"api.request"/);
  assert.doesNotMatch(first, /request_id|runtime|private/);

  process.env.CATALOG_LOG_FIELDS =
    "status,event,request_id,status, pathname,__proto__";
  await getProvider("private-provider");
  assert.equal(
    info.mock.calls[1]?.arguments[0],
    '{"status":200,"event":"api.request"}',
  );
  process.env.CATALOG_LOG_FORMAT = "plain";
  await getProvider("private-provider");
  assert.equal(info.mock.calls[2]?.arguments[0], "status=200 api.request");
  process.env.CATALOG_LOG_FIELDS = "request_id";
  await getProvider("private-provider");
  process.env.CATALOG_LOG_LEVEL = "critical";
  delete process.env.CATALOG_LOG_FIELDS;
  await getProvider("private-provider");
  assert.equal(info.mock.calls.length, 3);
});
