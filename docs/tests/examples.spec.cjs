const { execFile } = require("node:child_process");
const { promisify } = require("node:util");
const { test, expect } = require("./coverage.cjs");
const groups = require("../content/operations/groups.json");
const run = promisify(execFile);
const api = "http://127.0.0.1:8114";

async function runExample(language, block) {
  const code = (await block.locator(".token-line").allTextContents()).join(
    "\n",
  );
  expect(code).toContain(api + "/v1/");
  let command;
  if (language === "cURL") {
    const match = /^curl -fsS '([^']+)'$/.exec(code.trim());
    expect(match).not.toBeNull();
    command = ["curl", ["-fsS", match[1]]];
  } else if (language === "Python") {
    command = ["python3", ["-c", code]];
  } else {
    command = [process.execPath, ["--input-type=module", "-e", code]];
  }
  const { stdout } = await run(...command, { timeout: 10000 });
  return stdout.startsWith("<?xml") ? stdout : JSON.parse(stdout);
}

// Excerpts show selected fields, often only one item from a longer result.
function excerpt(value) {
  if (Array.isArray(value)) return expect.arrayContaining(value.map(excerpt));
  if (value === null || typeof value !== "object") return value;
  return expect.objectContaining(
    Object.fromEntries(
      Object.entries(value).map(([key, field]) => [key, excerpt(field)]),
    ),
  );
}

test("all three Quick Start tabs return the documented offering and prices", async ({
  page,
}) => {
  await page.goto("./");
  for (const language of ["cURL", "Python", "TypeScript"]) {
    await page.getByRole("tab", { name: language }).click();
    const response = await runExample(language, page.getByRole("tabpanel"));
    const model = response.models[0];
    expect(model.provider).toBe("cerebras");
    expect(model.upstream_id).toBe("inkling-2-small");
    expect(Number(model.prices.input)).toBe(0.19);
    expect(Number(model.prices.output)).toBe(1.5);
    expect(response.sources).toContainEqual(
      expect.objectContaining({ url: model.price_source, stale: false }),
    );
  }
});

for (const { title, url } of Object.values(groups).flat()) {
  test(
    "published examples for " + title + " match the API",
    async ({ page }) => {
      await page.goto("." + url);
      const response = page.getByRole("region", { name: "Response example" });
      const body = await response.locator("pre").textContent();
      const xml = body.startsWith("<rss");
      const expected = xml
        ? await page.evaluate(
            (source) =>
              new DOMParser()
                .parseFromString(source, "application/xml")
                .querySelector("channel > title")?.textContent,
            body,
          )
        : JSON.parse(body);
      const languageButton = page.getByRole("button", {
        name: /^Request language:/,
      });
      await expect(languageButton).toBeEnabled();
      for (const language of ["cURL", "Python", "TypeScript"]) {
        if (language !== "cURL") {
          await languageButton.click();
          await page.getByRole("menuitemradio", { name: language }).click();
        }
        await expect(languageButton).toHaveText(language);
        const result = await runExample(
          language,
          page.locator(".api-request pre"),
        );
        if (xml) {
          expect(expected).toBeTruthy();
          const actual = await page.evaluate((source) => {
            const doc = new DOMParser().parseFromString(
              source,
              "application/xml",
            );
            return {
              title: doc.querySelector("channel > title")?.textContent,
              item: doc.querySelector("channel item link")?.textContent,
            };
          }, result);
          expect(actual.title, language).toBe(expected);
          expect(actual.item, language).toContain(
            "/models/cerebras/gpt-oss-120b",
          );
        } else expect(result, language).toEqual(excerpt(expected));
      }
    },
  );
}
