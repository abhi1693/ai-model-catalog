import { expect, test } from "./fixtures";
import { chooseOption } from "./choices";
import { getEstimateCostUrl, getListChangesUrl } from "../src/api/catalog";

const sample = { provider: "openai", upstream_id: "example-a" };

test("inspect estimates, tier boundaries, comparison evidence and history by keyboard", async ({
  page,
}) => {
  await page.goto("/models/openai/example-a");
  const toggle = page.getByRole("button", { name: "Estimate cost" });
  await toggle.focus();
  await page.keyboard.press("Enter");
  await expect(toggle).toHaveAttribute("aria-expanded", "true");
  await page.getByLabel("Uncached input tokens").fill("272001");
  await page.getByLabel("Output tokens", { exact: true }).fill("1000");
  await page.getByLabel("Requests", { exact: true }).fill("2");
  await page.getByRole("button", { name: "Calculate" }).click();
  const result = page.getByRole("region", { name: "Cost breakdown" });
  await expect(result).toContainText("$1.103004");
  await expect(result).toContainText("Context > 272,000");
  await page.getByLabel("Batch processing").check();
  await expect(result).toHaveCount(0);
  await page.getByRole("button", { name: "Calculate" }).click();
  await expect(result).toContainText("$0.551502");
  await page.getByRole("button", { name: "Cache and usage" }).click();
  await page.getByLabel("Cache write tokens").fill("500");
  await chooseOption(page, "Cache duration", "12h");
  await page.getByRole("button", { name: "Calculate" }).click();
  await expect(result).toContainText("Partial estimate");
  await page.getByLabel("Batch processing").uncheck();
  await page.getByRole("button", { name: "Calculate" }).click();
  await expect(result).toContainText("$1.108004");
  await expect(
    page.getByRole("region", { name: "Price sources" }),
  ).toContainText("LiteLLM");
  await expect(
    page.getByRole("region", { name: "Price sources" }),
  ).toContainText("Different input");
  await page.getByRole("button", { name: "Price history" }).click();
  await expect(
    page.getByRole("region", { name: "Price history" }),
  ).toContainText("No price changes observed");
});

test("estimate on a narrow screen with a resolution variant and a routed provider", async ({
  page,
}) => {
  await page.setViewportSize({ width: 360, height: 800 });
  await page.goto("/models/vercel/sample/render");
  await page.getByRole("button", { name: "Estimate cost" }).click();
  await page.getByLabel("Video seconds").fill("3");
  await chooseOption(page, "Resolution", "1080p");
  await page.getByRole("button", { name: "Calculate" }).click();
  await expect(
    page.getByRole("region", { name: "Cost breakdown" }),
  ).toContainText("$0.90");
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(360);
  await page.goto("/models/huggingface/sample/rapid");
  await page.getByRole("button", { name: "Estimate cost" }).click();
  await chooseOption(page, "Route", "cloud");
  await page.getByLabel("Uncached input tokens").fill("1000");
  await page.getByLabel("Output tokens", { exact: true }).fill("0");
  await page.getByRole("button", { name: "Calculate" }).click();
  await expect(
    page.getByRole("region", { name: "Cost breakdown" }),
  ).toContainText("$0.001");
});

test("the comparison uses one workload with provider-specific rates", async ({
  page,
}) => {
  await page.goto("/");
  for (const id of ["cerebras/inkling-2-small", "openai/gpt-6.2-sol"]) {
    await page.getByRole("searchbox").fill(id);
    await page
      .getByRole("row")
      .filter({ has: page.locator('a[href="/models/' + id + '"]') })
      .getByRole("button", { name: "Add to comparison" })
      .click();
  }
  await page.getByRole("button", { name: "Compare 2 models" }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByRole("button", { name: "Estimate cost" }).click();
  await dialog.getByLabel("Uncached input tokens").fill("1000");
  await dialog.getByLabel("Output tokens", { exact: true }).fill("1000");
  await dialog.getByRole("button", { name: "Calculate" }).click();
  await expect(
    dialog.getByRole("region", { name: "Cost breakdown" }),
  ).toContainText("$0.00169");
  await expect(
    dialog.getByRole("region", { name: "Cost breakdown" }),
  ).toContainText("$0.012");
});

test("a failed calculation and a failed history request can each retry", async ({
  page,
}) => {
  await page.goto("/models/openai/example-a");
  const quote = "**" + getEstimateCostUrl(sample).split("?")[0] + "?**";
  const changes = "**" + getListChangesUrl(sample).split("?")[0] + "?**";
  await page.route(quote, (route) =>
    route.fulfill({ status: 503, json: { detail: "Catalog unavailable" } }),
  );
  await page.route(changes, (route) =>
    route.fulfill({
      status: 503,
      json: { detail: "Change history unavailable" },
    }),
  );
  await page.getByRole("button", { name: "Estimate cost" }).click();
  await page.getByRole("button", { name: "Calculate" }).click();
  await expect(
    page.getByText("Could not calculate this estimate."),
  ).toBeVisible();
  await page.unroute(quote);
  await page.getByRole("button", { name: "Retry" }).click();
  await expect(
    page.getByRole("region", { name: "Cost breakdown" }),
  ).toContainText("$0.002");
  await page.getByRole("button", { name: "Price history" }).click();
  await expect(page.getByText("Could not load price history.")).toBeVisible();
  await page.unroute(changes);
  await page.getByRole("button", { name: "Retry" }).click();
  await expect(
    page.getByRole("region", { name: "Price history" }),
  ).toContainText("No price changes observed");
});

test("Markdown explains price provenance, recurring rules and the generated quote URL", async ({
  request,
}) => {
  const response = await request.get("/models/openai/example-a.md");
  const content = await response.text();
  expect(content).toContain("Standard price comparison");
  expect(content).toContain("Different input");
  expect(content).toContain(
    getEstimateCostUrl({ ...sample, input_tokens: 1000, output_tokens: 200 }),
  );
  expect(content).toContain(getListChangesUrl(sample));
  expect(content).toContain("12h");
  const timed = await (
    await request.get("/models/deepseek/sample-flash.md")
  ).text();
  expect(timed).toContain("01:00–04:00 UTC");
  expect(timed).toContain("Chinese public holidays");
});

test("transcription options, realtime duration and video tokens have separate units", async ({
  page,
}) => {
  const open = async (path: string) => {
    await page.goto("/models/vercel/sample/" + path);
    await page.getByRole("button", { name: "Estimate cost" }).click();
  };
  const calculate = page.getByRole("button", { name: "Calculate" });
  const result = page.getByRole("region", { name: "Cost breakdown" });
  await open("voice");
  await page.getByLabel("Audio input seconds").fill("60");
  await page.getByRole("checkbox", { name: "Diarize" }).check();
  await calculate.click();
  await expect(result).toContainText("Partial estimate");
  await page.getByRole("checkbox", { name: "Streaming" }).check();
  await calculate.click();
  await expect(result).toContainText("$0.03");
  await open("live");
  await page.getByLabel("Session seconds").fill("20");
  await page.getByLabel("Client messages").fill("3");
  await calculate.click();
  await expect(result).toContainText("$0.03868");
  await open("tokens");
  await page.getByLabel("Billable video tokens").fill("5000");
  await chooseOption(page, "Resolution", "720p");
  await chooseOption(page, "Input video", "Yes");
  await calculate.click();
  await expect(result).toContainText("$0.0215");
});

test("the model page keeps source comparisons and history out of the way until opened", async ({
  page,
}) => {
  await page.goto("/models/cerebras/gpt-oss-120b");
  const evidence = page.getByRole("region", { name: "Price sources" });
  await expect(evidence.getByText("Same base prices")).toHaveCount(0);
  await expect(evidence.getByRole("table")).toBeHidden();
  await evidence.getByRole("button", { name: /sources/i }).click();
  await expect(
    evidence.getByRole("table", { name: "Price comparison" }),
  ).toBeVisible();
  await evidence.getByRole("button", { name: "Price history" }).click();
  await expect(
    evidence.getByRole("table", { name: "Price comparison" }),
  ).toBeHidden();
  await expect(
    evidence.getByRole("table", { name: /Price changes/ }),
  ).toBeVisible();
  await expect(
    evidence.getByRole("region", { name: "Price history" }),
  ).toBeVisible();
  await expect(
    evidence.getByRole("link", { name: "Model RSS feed" }),
  ).toHaveAttribute("href", /provider=cerebras/);
});

test("a variant is labeled as a starting price before a selection, never as a flat fee", async ({
  page,
}) => {
  await page.goto("/models/vercel/sample/render");
  await expect(page.getByRole("table", { name: "Pricing" })).toContainText(
    "From $0.15",
  );
  await page.goto("/providers/vercel");
  const row = page
    .getByRole("row")
    .filter({ has: page.getByRole("link", { name: "sample/render" }) });
  await expect(row).toContainText("From $0.15");
});

test("grounding searches use the prior monthly allowance once across repeated requests", async ({
  page,
}) => {
  await page.goto("/models/gemini/gemini-4-carbon");
  await page.getByRole("button", { name: "Estimate cost" }).click();
  await page.getByLabel("Uncached input tokens").fill("0");
  await page.getByLabel("Output tokens", { exact: true }).fill("0");
  await page.getByLabel("Web searches").fill("2");
  await page.getByLabel("Requests", { exact: true }).fill("3");
  await page.getByRole("button", { name: "Cache and usage" }).click();
  await page.getByLabel("Prior searches this month").fill("4999");
  await page.getByRole("button", { name: "Calculate" }).click();
  await expect(
    page.getByRole("region", { name: "Cost breakdown" }),
  ).toContainText("$0.07");
  await page.getByLabel("Map searches", { exact: true }).fill("1");
  await page.getByLabel("Prior Maps searches this month").fill("4998");
  await page.getByRole("button", { name: "Calculate" }).click();
  const result = page.getByRole("region", { name: "Cost breakdown" });
  await expect(result).toContainText("$0.084 USD");
  await expect(result).toContainText("Maps searches");
});

test("only an open pricing panel highlights its button, including after closing on hover", async ({
  page,
}) => {
  await page.goto("/models/cerebras/gpt-oss-120b");
  const actions = page.getByRole("region", { name: "Price sources" });
  const estimate = actions.getByRole("button", { name: "Estimate cost" });
  const history = actions.getByRole("button", { name: "Price history" });
  const ink = await history.evaluate((el) => getComputedStyle(el).color);
  await expect(estimate).toHaveAttribute("aria-expanded", "false");
  await expect(estimate).toHaveCSS("color", ink);
  const background = await history.evaluate(
    (el) => getComputedStyle(el).backgroundColor,
  );
  await expect(estimate).toHaveCSS("background-color", background);
  await estimate.click();
  await expect(estimate).toHaveAttribute("aria-expanded", "true");
  await expect(estimate).not.toHaveCSS("color", ink);
  const accent = await estimate.evaluate((el) => getComputedStyle(el).color);
  await history.click();
  await expect(estimate).toHaveCSS("color", ink);
  await expect(history).toHaveCSS("color", accent);
  await history.click();
  await expect(history).toHaveAttribute("aria-expanded", "false");
  await expect(history).toHaveCSS("color", ink);
  await estimate.click();
  await estimate.click();
  await expect(estimate).toHaveCSS("color", ink);
});

test.describe("server-rendered pricing", () => {
  test.use({ javaScriptEnabled: false });

  test("all pricing actions still work before the app starts", async ({
    page,
  }) => {
    await page.goto("/models/cerebras/gpt-oss-120b");
    const actions = page.getByRole("region", { name: "Price sources" });
    const sources = actions.getByRole("button", { name: /sources$/i });
    await sources.click();
    const table = actions.getByRole("table", { name: "Price comparison" });
    await expect(table).toBeVisible();
    await expect(
      table.getByRole("row").filter({ hasText: "Cerebras" }),
    ).toContainText("Official");
    await expect(
      table.getByRole("row").filter({ hasText: "Models.dev" }),
    ).toContainText("Third party");
    await actions.getByRole("button", { name: "Price history" }).press("Enter");
    await expect(table).toBeHidden();
    await expect(
      actions.getByRole("link", { name: "Model RSS feed" }),
    ).toHaveAttribute("href", /provider=cerebras/);
    await actions.getByRole("button", { name: "Estimate cost" }).click();
    await expect(
      actions.getByRole("link", { name: "Model RSS feed" }),
    ).toBeHidden();
    await page.getByLabel("Uncached input tokens").fill("1500");
    await page.getByLabel("Output tokens", { exact: true }).fill("500");
    await page.getByRole("button", { name: "Calculate" }).click();
    await expect(page).toHaveURL(/\/v1\/estimate\?/);
    const params = new URL(page.url()).searchParams;
    expect(params.get("provider")).toBe("cerebras");
    expect(params.get("upstream_id")).toBe("gpt-oss-120b");
    expect(params.get("input_tokens")).toBe("1500");
    await expect(page.locator("body")).toContainText('"total"');
  });

  test("unused media counts do not invalidate a native estimate", async ({
    page,
  }) => {
    await page.goto("/models/openai/gpt-image-2");
    await page.getByRole("button", { name: "Estimate cost" }).click();
    await page.getByLabel("Uncached input tokens").fill("1000");
    await page.getByLabel("Image output tokens").fill("200");
    await page.getByRole("button", { name: "Calculate" }).click();
    await expect(page).toHaveURL(/\/v1\/estimate\?/);
    const result: unknown = JSON.parse(await page.locator("body").innerText());
    if (!result || typeof result !== "object" || !("total" in result))
      throw new Error("Missing total");
    expect(Number(result.total)).toBe(0.011);
  });
});

test("clearing advanced inputs removes the time, duration and quantities from the request", async ({
  page,
}) => {
  await page.goto("/models/openai/example-a");
  await page.getByRole("button", { name: "Estimate cost" }).click();
  await page.getByRole("button", { name: "Cache and usage" }).click();
  const at = page.getByLabel("Execution time (UTC)");
  const input = page.getByLabel("Uncached input tokens");
  await chooseOption(page, "Cache duration", "12h");
  await at.fill("2027-01-01T03:45");
  const calculate = page.getByRole("button", { name: "Calculate" });
  const endpoint = getEstimateCostUrl(sample).split("?")[0];
  const submitted = () =>
    page.waitForRequest((req) => new URL(req.url()).pathname === endpoint);
  const first = submitted();
  await calculate.click();
  const params = new URL((await first).url()).searchParams;
  expect(params.get("cache_ttl")).toBe("12h");
  expect(params.get("at")).toBe("2027-01-01T03:45Z");
  await chooseOption(page, "Cache duration", "Default");
  await at.clear();
  await input.clear();
  const next = submitted();
  await calculate.click();
  const cleared = new URL((await next).url()).searchParams;
  for (const key of ["cache_ttl", "input_tokens", "at"])
    expect(cleared.has(key), key).toBe(false);
});

test("clearing a required video variant explains why an estimate is unavailable", async ({
  page,
}) => {
  await page.goto("/models/vercel/sample/tokens");
  await page.getByRole("button", { name: "Estimate cost" }).click();
  await chooseOption(page, "Resolution", "720p");
  await chooseOption(page, "Input video", "No");
  await chooseOption(page, "Resolution", "Choose");
  await chooseOption(page, "Input video", "Choose");
  await page.getByRole("button", { name: "Calculate" }).click();
  await expect(
    page.getByRole("region", { name: "Cost breakdown" }),
  ).toContainText("Estimate unavailable");
});

test("document pages are billed per request", async ({ page }) => {
  await page.goto("/models/mistral/mistral-ocr-test");
  await page.getByRole("button", { name: "Estimate cost" }).click();
  await page.getByLabel("Document pages").fill("12");
  await page.getByLabel("Requests", { exact: true }).fill("2");
  await page.getByRole("button", { name: "Calculate" }).click();
  await expect(
    page.getByRole("region", { name: "Cost breakdown" }),
  ).toContainText("$0.096");
});

test("Lyria prices and estimates count songs on a shared price sheet", async ({
  page,
}) => {
  await page.setViewportSize({ width: 360, height: 800 });
  for (const [variant, rate, total] of [
    ["clip", "$0.04", "$0.12"],
    ["pro", "$0.08", "$0.24"],
  ]) {
    await page.goto("/models/gemini/lyria-3-" + variant + "-preview");
    await expect(
      page.getByRole("heading", { name: "Pricing USD per song" }),
    ).toBeVisible();
    const pricing = page.getByRole("table", { name: "Pricing", exact: true });
    await expect(pricing.getByRole("columnheader")).toHaveText(
      "Song generation",
    );
    await expect(pricing.getByRole("cell")).toHaveText(rate);
    await page.getByRole("button", { name: "Estimate cost" }).press("Enter");
    await page.getByRole("spinbutton", { name: "Songs" }).fill("3");
    await page.getByRole("button", { name: "Calculate" }).press("Enter");
    const result = page.getByRole("region", { name: "Cost breakdown" });
    await expect(result).toContainText("3 × " + rate + " / 1 song");
    await expect(result).toContainText(total);
  }
});

test("video estimates use the selected mode and fractional megapixel-seconds", async ({
  page,
}) => {
  await page.goto("/models/openrouter/lab/scale");
  await page.getByRole("button", { name: "Estimate cost" }).click();
  await page.getByLabel("Video megapixel-seconds").fill("2.5");
  await chooseOption(page, "Mode", "creative");
  await page.getByRole("button", { name: "Calculate" }).click();
  await expect(
    page.getByRole("region", { name: "Cost breakdown" }),
  ).toContainText("$0.125");
  await expect(
    page.getByRole("region", { name: "Cost breakdown" }),
  ).toContainText("2.5 × $0.05 / 1 megapixel-second");
});

test("provider-reported billing identifies its source and never quotes the fallback", async ({
  page,
  request,
}) => {
  const path = "/models/aimlapi/tencent/hy4.1-flash";
  await page.goto(path);
  const notice =
    "The provider reports the final charge. Listed token prices are estimates.";
  await expect(page.getByText(notice)).toBeVisible();
  await expect(
    page.getByRole("group", { name: "Current price source" }),
  ).toContainText("Official");
  await expect(page.getByRole("button", { name: "Estimate cost" })).toHaveCount(
    0,
  );
  const markdown = await request.get(path + ".md");
  expect(markdown.ok()).toBeTruthy();
  expect(await markdown.text()).toContain(notice);
});

test("a router explains variable pricing without offering a fixed quote", async ({
  page,
}) => {
  await page.goto("/models/openrouter/lab/auto");
  await expect(
    page.getByText("Pricing depends on which models handle the request."),
  ).toBeVisible();
  await expect(page.getByRole("button", { name: "Estimate cost" })).toHaveCount(
    0,
  );
});

test("separate image and search prices leave chat token charges unresolved", async ({
  page,
  request,
}) => {
  const path = "/models/openrouter/lab/partial";
  await page.goto(path);
  const notice = "Missing rates · Text input, text output";
  await expect(page.getByText(notice)).toBeVisible();
  const markdown = await request.get(path + ".md");
  expect(await markdown.text()).toContain(notice);
  await page.getByRole("button", { name: "Estimate cost" }).click();
  await expect(page.getByLabel("Uncached input tokens")).toHaveCount(0);
  await page.getByLabel("Input images").fill("2");
  await page.getByRole("button", { name: "Calculate" }).click();
  await expect(
    page.getByRole("region", { name: "Cost breakdown" }),
  ).toContainText("$0.04");
});

test("image estimates split the minimum and extra output for each request", async ({
  page,
}) => {
  await page.setViewportSize({ width: 320, height: 800 });
  await page.goto(
    "/models/cloudflare-workers-ai/%40cf/black-forest-labs/flux-2-klein-9b?panel=estimate",
  );
  const table = page.getByRole("table", { name: "Pricing", exact: true });
  await expect(table).toContainText("First output MP");
  await expect(table).toContainText("Additional output MP");
  const form = page.getByRole("form", { name: "Usage per request" });
  await form.getByLabel("Input megapixels").fill("0.5");
  await form.getByLabel("Output megapixels", { exact: true }).fill("2.5");
  await form.getByLabel("Requests", { exact: true }).fill("2");
  await form.getByRole("button", { name: "Calculate" }).click();
  const result = page.getByRole("region", { name: "Cost breakdown" });
  await expect(result).toContainText("$0.038");
  await expect(result).toContainText("First megapixel");
  await expect(result).toContainText("Additional megapixels");
  await expect(result).toContainText("Input megapixels");
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(320);
});

test("billed tiles and diffusion steps use the model's own billing formula", async ({
  page,
}) => {
  await page.setViewportSize({ width: 320, height: 800 });
  for (const [model, expected] of [
    ["flux-2-dev", "$0.02472"],
    ["flux-1-schnell", "$0.0019008"],
  ]) {
    await page.goto(
      "/models/cloudflare-workers-ai/%40cf/black-forest-labs/" +
        model +
        "?panel=estimate",
    );
    const form = page.getByRole("form", { name: "Usage per request" });
    const estimate = page.getByRole("region", { name: "Cost breakdown" });
    const calculate = form.getByRole("button", { name: "Calculate" });
    const tiles = form.getByLabel("Output tiles");
    const steps = form.getByLabel("Diffusion steps");
    await expect(tiles).toHaveValue("");
    await tiles.fill("4");
    await calculate.click();
    await expect(estimate).toContainText("diffusion steps");
    await steps.fill("4");
    await form.getByLabel("Requests", { exact: true }).fill("3");
    if (model === "flux-2-dev") {
      await form.getByLabel("Input tiles").fill("2");
      await expect(
        page.getByRole("heading", { name: /Pricing/ }),
      ).toContainText("per 512 × 512 tile per step");
    } else {
      await expect(form.getByLabel("Input tiles")).toHaveCount(0);
      await expect(
        page.getByRole("columnheader", { name: "Per diffusion step" }),
      ).toBeVisible();
      await expect(
        page.getByRole("columnheader", { name: "Per 512 × 512 tile" }),
      ).toBeVisible();
    }
    await calculate.click();
    await expect(estimate).toContainText(expected);
    await expect(estimate).not.toContainText("Partial estimate");
    expect(
      await page.evaluate(() => document.documentElement.scrollWidth),
    ).toBeLessThanOrEqual(320);
  }
});

test("the estimate credits only sources that supplied its charges", async ({
  page,
}) => {
  await page.setViewportSize({ width: 320, height: 820 });
  const result = page.getByRole("region", { name: "Cost breakdown" });
  const source = result.getByRole("group", { name: "Estimate price source" });
  for (const [id, origin, domain] of [
    ["huggingface/sample/rapid", "Official", "router.huggingface.co"],
    ["openai/gpt-6.2-sol", "Third party", "models.dev"],
    ["cerebras/gpt-oss-120b", "Official", "api.cerebras.ai"],
  ]) {
    await page.goto("/models/" + id + "?panel=estimate");
    if (id.startsWith("huggingface/"))
      await chooseOption(page, "Route", "cloud");
    await page.getByRole("button", { name: "Calculate" }).press("Enter");
    await expect(result).toContainText("Estimated cost");
    await expect(source).toHaveCount(1);
    await expect(source.getByText(origin, { exact: true })).toBeVisible();
    const link = source.getByRole("link");
    const href = await link.getAttribute("href");
    expect(new URL(href ?? "").origin).toBe("https://" + domain);
    await expect(result.getByTitle(/Rate source for/).first()).toHaveAttribute(
      "href",
      href ?? "",
    );
    await expect(source.locator("time")).toHaveAttribute("datetime", /T/);
    expect(
      await result.evaluate((el) => el.scrollWidth <= el.clientWidth),
    ).toBe(true);
  }
});

test("energy billing labels the listed rates and keeps them out of fixed estimates", async ({
  page,
  request,
}) => {
  await page.setViewportSize({ width: 320, height: 820 });
  for (const [id, explanation, input] of [
    [
      "qwen-3.8-27b-flex",
      "The listed token prices cap the cost of a request",
      "$0.2925",
    ],
    [
      "deepseek-v4.1-flash-speed",
      "Speed lane charges can exceed the listed token prices",
      "$0.15",
    ],
    ["bison-1", "The listed token prices cap the cost of a request", "$0.18"],
  ]) {
    const path = "/models/neuralwatt/" + id;
    await page.goto(path);
    const table = page.getByRole("table", { name: "Listed token prices" });
    await expect(table).toContainText(input);
    await expect(page.getByText(explanation, { exact: false })).toBeVisible();
    await expect(
      page.getByRole("button", { name: "Estimate cost" }),
    ).toHaveCount(0);
    await expect(
      page.getByRole("group", { name: "Current price source" }),
    ).toContainText("Official");
    expect(
      await page
        .locator("html")
        .evaluate((node) => node.scrollWidth <= node.clientWidth),
    ).toBe(true);
    const response = await request.get(path + ".md");
    expect(response.ok()).toBe(true);
    const markdown = await response.text();
    expect(markdown).toContain(explanation);
    expect(markdown).toContain("Listed (USD per 1M tokens)");
    expect(markdown).toContain(input);
    expect(markdown).not.toContain("Example cost");
  }
});

test("AssemblyAI Gateway starts with US rates and switches to global routing explicitly", async ({
  page,
}) => {
  await page.goto("/models/assemblyai-llm-gateway/claude-haiku-5-5");
  await expect(
    page.getByText(/Default prices apply to the US endpoint/),
  ).toBeVisible();
  await page.getByRole("button", { name: "Estimate cost" }).press("Enter");
  const form = page.getByRole("form", { name: "Usage per request" });
  await form.getByLabel("Uncached input tokens").fill("1000");
  await form.getByLabel("Output tokens", { exact: true }).fill("1000");
  const calculate = form.getByRole("button", { name: "Calculate" });
  const result = page.getByRole("region", { name: "Cost breakdown" });
  await calculate.click();
  await expect(result).toContainText("$0.00066 USD");
  await chooseOption(page, "Route", "global");
  await expect(result).toHaveCount(0);
  await calculate.click();
  await expect(result).toContainText("$0.0006 USD");
  await expect(result.getByText("Official")).toBeVisible();
  await expect(page).toHaveURL(/route=global/);
  const logo = page
    .getByRole("group", { name: "Model identity" })
    .locator("img");
  await expect(logo).toHaveAttribute("src", /\/logos\/assemblyai\.svg$/);
  await expect
    .poll(() =>
      logo.evaluate(
        (el) => el instanceof HTMLImageElement && el.naturalWidth > 0,
      ),
    )
    .toBe(true);
});
