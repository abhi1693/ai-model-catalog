import { defineConfig } from "@playwright/test";
import config from "./playwright.config";

export default defineConfig(config, {
  forbidOnly: true,
  testMatch: ["**/*.spec.ts", "**/analytics.ci.ts"],
  workers: 3,
  reporter: [["line"], ["junit", { outputFile: "reports/browser.xml" }]],
  webServer: [
    {
      command: "uv run --locked python -m tests.browser",
      cwd: "../backend",
      url: "http://127.0.0.1:8100/v1/browse",
      gracefulShutdown: { signal: "SIGTERM", timeout: 5000 },
    },
    {
      command:
        "node node_modules/next/dist/bin/next start --hostname 127.0.0.1",
      env:
        process.env.BROWSER_COVERAGE === "1"
          ? { NODE_V8_COVERAGE: ".next/coverage/server" }
          : {},
      url: "http://127.0.0.1:3000/",
      gracefulShutdown: { signal: "SIGTERM", timeout: 5000 },
    },
    {
      command:
        "node node_modules/next/dist/bin/next start --hostname 127.0.0.1 --port 3001",
      env: {
        CATALOG_GTM_ID: "GTM-TEST123",
        NODE_V8_COVERAGE: ".next/coverage/server",
      },
      url: "http://127.0.0.1:3001/",
      gracefulShutdown: { signal: "SIGTERM", timeout: 5000 },
    },
  ],
});
