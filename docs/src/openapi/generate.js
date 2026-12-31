const { randomUUID } = require("node:crypto");
const fs = require("node:fs");
const path = require("node:path");

const guide = require("./guide");
const root = path.resolve(__dirname, "../../content/operations");
const contract = path.resolve(__dirname, "../../../frontend/openapi.json");

const slug = (name) => name.toLowerCase().replaceAll(" ", "-");

function publish(dest, content) {
  try {
    if (fs.readFileSync(dest, "utf8") === content) return;
  } catch (error) {
    if (error.code !== "ENOENT") throw error;
  }
  const temp = dest + "." + randomUUID();
  fs.writeFileSync(temp, content, { flag: "wx" });
  try {
    fs.renameSync(temp, dest);
  } finally {
    fs.rmSync(temp, { force: true });
  }
}

function generate() {
  const raw = fs.readFileSync(contract, "utf8");
  const spec = JSON.parse(raw);
  publish(path.resolve(__dirname, "../../static/openapi.json"), raw);
  function resolveReference(key, value) {
    if (!value?.$ref) return value;
    const schema = spec.components.schemas[value.$ref.split("/").pop()];
    if (!schema) throw new Error("Unknown schema " + value.$ref);
    return schema;
  }
  const entries = Object.entries(guide).flatMap(([group, items]) =>
    Object.entries(items).map(([id, item]) => [id, { ...item, group }]),
  );
  const details = new Map(entries);
  const descriptions = {
    q: "Match a model name, identifier or provider.",
    provider: "Provider ID from GET /v1/providers.json.",
    upstream_id: "Exact upstream ID, including any namespace and slashes.",
    ids: "Repeat ids for each provider/upstream_id in the desired order.",
    capability: "Repeat to require all selected capabilities.",
    parameter: "Repeat to require all selected request parameters.",
    type: "Repeat or separate model types with commas.",
    include: "Opt in to named subscription providers.",
    min_context: "Minimum context window in tokens.",
    priced: "Filter on whether a price is available.",
    offset: "Number of results to skip, starting at zero.",
    canonical_id: "Match the lab identifier across hosts.",
  };

  const files = new Map();
  const groups = Object.fromEntries(
    Object.keys(guide).map((name) => [name, []]),
  );
  for (const [route, methods] of Object.entries(spec.paths)) {
    if (!route.startsWith("/v1/"))
      throw new Error("Unexpected catalog path " + route);
    for (const [verb, operation] of Object.entries(methods)) {
      const id = operation.operationId;
      if (!/^[a-z][a-zA-Z0-9]*$/.test(id ?? "") || files.has(id + ".mdx"))
        throw new Error(
          "Missing, invalid or duplicate OpenAPI operationId for " + route,
        );
      const entry = details.get(id);
      if (!entry)
        throw new Error("Document " + id + " in src/openapi/guide.js");
      const { title, group, inputs = {}, excerpt } = entry;
      const description = operation.description || entry.description;
      const parameters = (operation.parameters ?? []).map((p) => ({
        ...p,
        description: p.description ?? descriptions[p.name],
      }));
      const responses = operation.responses;
      const content = responses["200"].content;
      (content["application/rss+xml"] ?? content["application/json"]).example =
        excerpt;
      if (responses["503"])
        responses["503"].content["application/json"].example = {
          detail:
            id === "getChangesRss" || id === "listChanges"
              ? "Change history unavailable"
              : "Catalog unavailable",
        };
      if (responses["404"]) {
        const detail =
          {
            getProvider: "Unknown provider",
            getShard: "Unknown provider",
            compareModels:
              "Unknown model. Search for exact provider and upstream IDs.",
          }[id] ?? "No matching provider and upstream ID";
        responses["404"].content["application/json"].example = { detail };
      }
      if (responses["422"]) {
        const field = parameters.find((p) => p.required);
        const issue = field
          ? {
              type: "missing",
              loc: [field.in, field.name],
              msg: "Field required",
            }
          : {
              type: "greater_than_equal",
              loc: ["query", "limit"],
              msg: "Input should be greater than or equal to 1",
            };
        if (field || parameters.some((p) => p.name === "limit"))
          responses["422"].content["application/json"].example = {
            detail: [issue],
          };
      }
      const method = verb.toUpperCase();
      const url = "/api-reference/" + slug(group) + "/" + slug(title) + "/";
      groups[group].push({ id, method, route, url, title });
      const front = {
        title,
        slug: url,
        description: description || method + " " + route,
        sidebar_label: title,
        sidebar_class_name: "operation-" + method,
        hide_table_of_contents: true,
        hide_title: true,
      };
      files.set(
        id + ".mdx",
        [
          "---",
          ...Object.entries(front).map(
            ([k, v]) => k + ": " + JSON.stringify(v),
          ),
          "---",
          'import Operation from "@site/src/openapi/Operation";',
          'import data from "./' + id + '.json";',
          "",
          "<Operation data={data} />",
          "",
        ].join("\n"),
      );
      files.set(
        id + ".json",
        JSON.stringify(
          {
            ...operation,
            description,
            method,
            route,
            title,
            inputs,
            parameters,
          },
          resolveReference,
        ),
      );
    }
  }

  for (const [name, list] of Object.entries(groups)) {
    const order = Object.keys(guide[name]);
    if (list.length !== order.length)
      throw new Error("Stale API guide in " + name);
    list.sort((a, b) => order.indexOf(a.id) - order.indexOf(b.id));
  }
  files.set("groups.json", JSON.stringify(groups));
  fs.mkdirSync(root, { recursive: true });
  for (const [name, content] of files) {
    publish(path.join(root, name), content);
  }
  // Remove operations dropped from the export on the next build.
  for (const name of fs.readdirSync(root)) {
    if (!files.has(name) && /^[a-zA-Z0-9]+\.(mdx|json)$/.test(name))
      fs.unlinkSync(path.join(root, name));
  }
}

module.exports = generate;
