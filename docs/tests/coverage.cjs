const fs = require("node:fs");
const { test: base, expect } = require("@playwright/test");

const test = base.extend({
  page: async ({ page, javaScriptEnabled }, run, info) => {
    await page.route("https://www.googletagmanager.com/**", (route) =>
      route.fulfill({ contentType: "application/javascript", body: "" }),
    );
    await run(page);
    // A no-script page never executes the instrumented browser bundle.
    if (!process.env.DOCS_COVERAGE || javaScriptEnabled === false) return;
    const coverage = await page.evaluate(() => window.__coverage__);
    if (!coverage)
      throw new Error("Missing browser coverage for " + info.title);
    fs.writeFileSync(info.outputPath("browser.json"), JSON.stringify(coverage));
  },
});

module.exports = { test, expect };
