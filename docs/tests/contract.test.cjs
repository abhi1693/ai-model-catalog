const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const contract = require("../../frontend/openapi.json");
const generate = require("../src/openapi/generate");
const root = path.resolve(__dirname, "../content/operations");

test("every exported operation has exactly one navigable reference with matching inputs and response codes", () => {
  generate();
  const entries = Object.values(
    require("../content/operations/groups.json"),
  ).flat();
  assert.deepEqual(
    new Set(entries.map((e) => e.route)),
    new Set(Object.keys(contract.paths)),
  );
  assert.equal(new Set(entries.map((e) => e.url)).size, entries.length);
  assert.deepEqual(require("../static/openapi.json"), contract);
  for (const { id, method, route, url } of entries) {
    const op = contract.paths[route][method.toLowerCase()];
    assert.equal(id, op.operationId);
    assert.ok(
      fs.readFileSync(path.join(root, id + ".mdx"), "utf8").includes(url),
    );
    const data = JSON.parse(
      fs.readFileSync(path.join(root, id + ".json"), "utf8"),
    );
    assert.deepEqual(Object.keys(data.responses), Object.keys(op.responses));
    const limited = data.responses[429];
    assert.equal(limited.headers["Retry-After"].schema.minimum, 1);
    assert.equal(limited.content["application/json"].schema.title, "Error");
    assert.deepEqual(
      (data.parameters ?? []).map((p) => p.name),
      (op.parameters ?? []).map((p) => p.name),
    );
    assert.match(data.description, /\w+ /);
    for (const p of data.parameters ?? []) {
      if (p.required) assert.ok(data.inputs[p.name], id + " needs " + p.name);
    }
  }
});

test("the model reference exposes nested token prices and validation failures", () => {
  const op = require("../content/operations/getModel.json");
  const json = (code) => op.responses[code].content["application/json"];
  const listing = json(200).schema.properties.models.items;
  const prices = listing.properties.prices.anyOf.find(
    (option) => option.type === "object",
  );
  assert.ok(prices.properties.input);
  assert.ok(prices.properties.output);
  assert.equal(
    json(404).example.detail,
    "No matching provider and upstream ID",
  );
  assert.equal(json(422).example.detail[0].loc[0], "query");
  assert.equal(json(503).example.detail, "Catalog unavailable");
});

test("only safe HTTP origins can be inserted into copyable terminal commands", () => {
  const parse = require("../src/parseServer");
  for (const invalid of [
    "https://user:password@host",
    "javascript:alert(1)",
    "https://host/path",
    "https://host?token=secret",
    "https://bad'url.com",
    "https://host;pwd",
    "https://host/#extra",
  ])
    assert.equal(parse(invalid), null);
  assert.equal(
    parse("https://models-api.wardnai.dev/"),
    "https://models-api.wardnai.dev",
  );
  assert.equal(parse("http://127.0.0.1:8100"), "http://127.0.0.1:8100");
  assert.equal(parse("http://127.0.0.1:8100/v1"), null);
});

test("RSS examples use XML while validation errors remain JSON", async () => {
  generate();
  const rss = require("../content/operations/getChangesRss.json");
  const { example } = await import("../src/openapi/examples.js");
  assert.match(
    rss.responses[200].content["application/rss+xml"].example,
    /<rss version="2.0">/,
  );
  assert.match(
    rss.responses[503].content["application/json"].example.detail,
    /history unavailable/,
  );
  assert.match(
    example("TypeScript", rss, "https://example.org").code,
    /response\.text\(\)/,
  );
  assert.match(
    example("Python", rss, "https://example.org").code,
    /response\.read\(\)/,
  );
});
