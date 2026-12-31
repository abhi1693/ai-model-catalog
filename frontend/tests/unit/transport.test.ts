import assert from "node:assert/strict";
import os from "node:os";
import test from "node:test";
import {
  type Error as CatalogError,
  type ChangePage,
  getChangesRss,
  getGetChangesRssUrl,
  listChanges,
} from "../../src/api/catalog";
import { ApiError } from "../../src/api/request";
import { localOrigin } from "../../src/catalog/local-origin";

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
  const page: ChangePage = {
    items: [],
    providers: [],
    latest_id: 0,
    has_more: false,
    first_observed_at: null,
    last_price_change: null,
  };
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
