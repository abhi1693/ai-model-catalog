import { test as base } from "@playwright/test";
import { mkdir, writeFile } from "node:fs/promises";

export { expect } from "@playwright/test";

export const test = base.extend({
  page: async ({ page, javaScriptEnabled }, run, info) => {
    // Chromium cannot attach the JS debugger to a script-free crawler context.
    if (process.env.BROWSER_COVERAGE !== "1" || !javaScriptEnabled)
      return run(page);
    await page.coverage.startJSCoverage({ resetOnNavigation: false });
    await run(page);
    const entries = await page.coverage.stopJSCoverage();
    const result = entries
      .filter(
        ({ url }) =>
          url.startsWith(info.project.use.baseURL + "/_next/static/chunks/") ||
          url.startsWith("http://127.0.0.1:3001/_next/static/chunks/"),
      )
      .map(({ url, functions, scriptId }) => ({ url, functions, scriptId }));
    const directory = ".next/coverage/browser";
    await mkdir(directory, { recursive: true });
    await writeFile(
      directory + "/" + info.testId + ".json",
      JSON.stringify({ result }),
    );
  },
});
