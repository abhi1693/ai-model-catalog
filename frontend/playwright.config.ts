import { defineConfig } from "@playwright/test";
import { apiOrigin } from "./tests/api";

// Point Node-side generated API calls at the same preview as the browser.
process.env.CATALOG_INTERNAL_API = apiOrigin;

export default defineConfig({
  testDir: "tests",
  testMatch: "**/*.spec.ts",
  fullyParallel: true,
  use: {
    baseURL: process.env.BASE_URL ?? "http://127.0.0.1:3000",
    trace: "retain-on-failure",
  },
  expect: { timeout: 5000 },
});
