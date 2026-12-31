import assert from "node:assert/strict";
import test from "node:test";

await test("a private server endpoint never appears in public API links", async () => {
  process.env.CATALOG_INTERNAL_API = "http://api:8100";
  process.env.CATALOG_API = "https://models-api.wardnai.dev/";
  const { serverApi, publicApiOrigin } =
    await import("../src/api/endpoints.ts?production");
  assert.equal(serverApi, "http://api:8100");
  assert.equal(
    publicApiOrigin("https://models.wardnai.dev"),
    "https://models-api.wardnai.dev",
  );
});

await test("a LAN browser can reach the API on the same machine as the preview", async () => {
  process.env.CATALOG_INTERNAL_API = "http://backend:8100";
  delete process.env.CATALOG_API;
  const { serverApi, publicApiOrigin } =
    await import("../src/api/endpoints.ts?compose");
  assert.equal(serverApi, "http://backend:8100");
  assert.equal(
    publicApiOrigin("http://192.168.42.16:3000"),
    "http://192.168.42.16:8100",
  );
});

await test("a single API origin works for both server and browser requests", async () => {
  delete process.env.CATALOG_INTERNAL_API;
  process.env.CATALOG_API = "https://api.example.org";
  const { serverApi, publicApiOrigin } =
    await import("../src/api/endpoints.ts?single");
  assert.equal(serverApi, "https://api.example.org");
  assert.equal(publicApiOrigin("https://example.org"), serverApi);
});
