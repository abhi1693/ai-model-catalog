const path = require("node:path");
const express = require("express");
const compression = require("compression");

module.exports = function createPreview(root, baseUrl) {
  const app = express();
  app.disable("x-powered-by");
  app.use(compression());
  app.get("/favicon.ico", (_, res) =>
    res.redirect(308, baseUrl + "wardn-ai.svg"),
  );
  if (baseUrl !== "/") app.get("/", (_, res) => res.redirect(baseUrl));
  app.use(
    baseUrl + "assets",
    express.static(path.join(root, "assets"), {
      maxAge: "1y",
      immutable: true,
    }),
  );
  app.use(baseUrl, express.static(root));
  return app;
};
