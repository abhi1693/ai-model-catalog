const parseServer = require("./src/parseServer");

function server(name, fallback) {
  const value = parseServer(process.env[name] || fallback);
  if (!value) throw new Error(name + " must be an HTTP(S) origin");
  return value;
}

const docs = new URL(
  process.env.CATALOG_DOCS_URL || "https://docs.wardnai.dev/models/",
);
if (
  !parseServer(docs.origin) ||
  docs.username ||
  docs.password ||
  docs.search ||
  docs.hash
) {
  throw new Error(
    "CATALOG_DOCS_URL must contain only the docs origin and optional path",
  );
}

module.exports = {
  url: docs.origin,
  baseUrl: docs.pathname.endsWith("/") ? docs.pathname : docs.pathname + "/",
  apiOrigin: server("CATALOG_API", "https://models-api.wardnai.dev"),
  siteOrigin: server("CATALOG_SITE_URL", "https://models.wardnai.dev"),
};
