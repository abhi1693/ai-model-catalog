const path = require("node:path");
const { parseArgs } = require("node:util");
const createPreview = require("./preview.cjs");
const { baseUrl } = require("../site.cjs");

const { values } = parseArgs({
  options: {
    host: { type: "string", default: "localhost" },
    port: { type: "string", default: "3100" },
    "no-open": { type: "boolean" },
  },
});
const root = path.resolve(__dirname, "../build");
const app = createPreview(root, baseUrl);
const server = app.listen(Number(values.port), values.host, () => {
  console.log(
    "Serving AI Model Catalog docs at http://" +
      values.host +
      ":" +
      values.port +
      baseUrl,
  );
});

process.once("SIGTERM", () => server.close());
