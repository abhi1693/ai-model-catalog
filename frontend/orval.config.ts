import { defineConfig } from "orval";

export default defineConfig({
  catalog: {
    input: "./openapi.json",
    output: {
      target: "./src/api/catalog.ts",
      client: "react-query",
      httpClient: "fetch",
      mode: "single",
      formatter: "prettier",
      override: {
        fetch: { includeHttpResponseReturnType: false },
        mutator: { path: "./src/api/request.ts", name: "request" },
      },
    },
  },
});
