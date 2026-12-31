const { defineConfig } = require("@playwright/test");

const baseURL = "http://127.0.0.1:4283/models/";
const api = "http://127.0.0.1:8114";

module.exports = defineConfig({
  testDir: "./tests",
  testMatch: "**/*.spec.cjs",
  fullyParallel: true,
  workers: 3,
  outputDir: "../artifacts/docs-playwright",
  use: { baseURL, trace: "retain-on-failure" },
  webServer: [
    {
      command: "npm run build && npm run serve -- --host 127.0.0.1 --port 4283",
      url: baseURL,
      env: {
        CATALOG_API: api,
        DOCS_GTM_ID: "GTM-DOCSTEST",
        CATALOG_RELEASE: "v1.2.0",
        NODE_OPTIONS: "--require=./tests/github-releases.cjs",
      },
      timeout: 180000,
      gracefulShutdown: { signal: "SIGTERM", timeout: 5000 },
    },
    {
      command: "uv run --locked --no-build python -m tests.browser",
      cwd: "../backend",
      url: api + "/v1/providers.json",
      env: { CATALOG_DOCS_URL: baseURL, TEST_API_PORT: new URL(api).port },
      gracefulShutdown: { signal: "SIGTERM", timeout: 5000 },
    },
  ],
});
