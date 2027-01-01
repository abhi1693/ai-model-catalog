const fs = require("node:fs");
const path = require("node:path");
const { load } = require("cheerio");
const sharp = require("sharp");
const thumbnails = require("../src/thumbnails");
const { compileSheet } = require("beasties/compiler");
const {
  collectPrograms,
  renderCriticalCss,
  scanHtml,
} = require("beasties/runtime");
const { createHash } = require("node:crypto");
const Turndown = require("turndown");
const { tables } = require("turndown-plugin-gfm");

const groups = require("../content/operations/groups.json");
const operations = new Map(
  Object.values(groups)
    .flat()
    .map((operation) => [operation.url, operation]),
);
const { paths } = require("../static/openapi.json");

const build = path.resolve(__dirname, "../build");
const markdown = new Turndown({
  headingStyle: "atx",
  codeBlockStyle: "fenced",
  bulletListMarker: "-",
});
markdown.use(tables);

function prepareCode($) {
  // Prism renders individual lines as divs with trailing breaks.
  $("pre").each((_, pre) => {
    const lines = $(pre).find(".token-line");
    if (!lines.length) return;
    const language = /language-[\w-]+/.exec(pre.attribs.class)?.[0];
    const code = lines
      .map((_, line) => $(line).text())
      .get()
      .join("\n");
    $(pre).empty().append($("<code>").addClass(language).text(code));
  });
  $(".guide-toolbar").each((_, list) => {
    const names = $(list)
      .find("[role=tab]")
      .map((_, tab) => $(tab).text())
      .get();
    $(list)
      .siblings("[role=tabpanel]")
      .each((i, panel) => {
        $(panel).prepend($("<h3>").text(names[i]));
      });
    $(list).remove();
  });
}

function fieldPaths($) {
  // Preserve the parent of each field after flattening expandable details.
  for (const term of $(".api-fields dt").get().toReversed()) {
    const parents = $(term).parents("dd").get().toReversed();
    const parts = parents.map((parent) => {
      const dt = $(parent).prev("dt");
      const suffix = dt.children("span").text().endsWith("[]") ? "[]" : "";
      return dt.children("code").text() + suffix;
    });
    const name = $(term).children("code");
    name.text([...parts, name.text()].join("."));
  }
}

function prepareOperation($, operation) {
  if (operation) {
    const { route, method } = operation;
    const { responses } = paths[route][method.toLowerCase()];
    const codes = $("<ul>");
    for (const [status, response] of Object.entries(responses)) {
      codes.append($("<li>").text(status + " " + response.description));
    }
    $(".response-example")
      .prepend(
        $("<h2>").text(
          "Response example (" +
            $(".api-status [aria-pressed=true]").text() +
            ")",
        ),
      )
      .append($("<h2>").text("Response codes"), codes);
  }
  fieldPaths($);
  $(".api-index dd a").wrap("<p>");
  $(".api-values code").after(" ");
  $(".api-fields summary span:last-child").remove();
  $(".api-fields summary:has(span)").remove();
  $(".api-input header, .api-path").children().after(" ");
  $("dt").each((_, term) => $(term).replaceWith($("<p>").html($(term).html())));
}

function readPage(url, base) {
  if (!url.href.startsWith(base.href) || !url.pathname.endsWith("/")) {
    throw new Error("Unexpected docs URL in sitemap: " + url.href);
  }
  const relative = url.pathname.slice(base.pathname.length);
  const dir = path.join(build, relative);
  const file = path.join(dir, "index.html");
  const html = fs.readFileSync(file, "utf8");
  const $ = load(html);
  const article = $("article .theme-doc-markdown");
  const title = article.find("h1").first().text();
  if (!title) throw new Error("Missing document title at " + url.href);
  prepareCode($);
  const operation = operations.get("/" + relative);
  prepareOperation($, operation);
  article.find("button > img").unwrap();
  article
    .find(".hash-link, svg, button, [popover], .theme-doc-toc-mobile")
    .remove();
  article.find('img[src^="data:"]').each((_, node) => {
    $(node).replaceWith($("<em>").text(node.attribs.alt));
  });
  article.find("a[href], img[src]").each((_, node) => {
    const attr = node.name === "a" ? "href" : "src";
    $(node).attr(attr, new URL($(node).attr(attr), url).href);
  });
  const text = markdown.turndown(article.html()) + "\n";
  const link = new URL("index.md", url);
  fs.writeFileSync(path.join(dir, "index.md"), text);
  return { title, text, link, relative, url, operation };
}

function catalog(base) {
  return {
    specVersion: "1.0",
    entries: [
      {
        identifier: "urn:air:" + base.hostname + ":ai-model-catalog",
        displayName: "AI Model Catalog API",
        type: "application/vnd.oai.openapi+json",
        url: new URL("openapi.json", base),
        representativeQueries: [
          "How do I check the price of a model on one provider?",
          "Which models support both tools and image input?",
          "How do I find a replacement for a deprecated model?",
        ],
      },
    ],
  };
}

function indexEntry({ title, link, operation }) {
  const endpoint = operation
    ? ": " + operation.method + " " + operation.route
    : "";
  return "- [" + title + "](" + link + ")" + endpoint;
}

function inlineStyles(base) {
  // Docusaurus keeps the first page's head during client navigation. Match
  // the complete set of published pages and keep one cacheable remainder
  // for dynamic controls. Never include the same rules in both downloads.
  const pages = new Map(
    fs.globSync("**/*.html", { cwd: build }).map((file) => {
      const target = path.join(build, file);
      return [target, fs.readFileSync(target, "utf8")];
    }),
  );
  const directory = path.join(build, "assets/css");
  for (const name of fs
    .readdirSync(directory)
    .filter((name) => name.endsWith(".css"))) {
    const href = base.pathname + "assets/css/" + name;
    const tag = '<link rel="stylesheet" href="' + href + '">';
    if (![...pages.values()].some((html) => html.includes(tag))) continue;
    const sheet = compileSheet(
      fs.readFileSync(path.join(directory, name), "utf8"),
      {
        href,
        allowRules: [
          // Keep the search input in place. Results and dropdowns can wait.
          /data-theme|cookie-|analytics-|navbar|\.menu|\.search(?:BarContainer|Icon|Input|Hint)/,
          // Docusaurus mounts code controls after hydration. Keep them
          // positioned over the example even on a slow connection.
          /\.buttonGroup|\.copyButton|\.wordWrapButton/,
        ],
      },
    );
    const tokens = scanHtml(
      [...pages.values()].join("\n"),
      collectPrograms([sheet]),
    );
    const { css, inverseCss } = renderCriticalCss(sheet, tokens, {
      inlineFonts: true,
      inverse: true,
    });
    let replacement = "<style>" + css + "</style>";
    if (inverseCss) {
      const suffix = createHash("sha256")
        .update(inverseCss)
        .digest("hex")
        .slice(0, 16);
      const file = "interactive." + suffix + ".css";
      fs.writeFileSync(path.join(directory, file), inverseCss);
      const link =
        '<link rel="stylesheet" href="' +
        base.pathname +
        "assets/css/" +
        file +
        '"';
      replacement +=
        link +
        ' media="print" onload="this.media=\'all\'"><noscript>' +
        link +
        "></noscript>";
    }
    for (const [file, html] of pages)
      pages.set(
        file,
        html.replace(tag, () => replacement),
      );
  }
  for (const [file, html] of pages) fs.writeFileSync(file, html);
}

async function buildThumbnails() {
  for (const name of fs.globSync("assets/images/*.png", { cwd: build })) {
    const file = path.join(build, name);
    const image = sharp(file);
    const { width } = await image.metadata();
    for (const preview of thumbnails(file, width)) {
      await image
        .clone()
        .resize(preview.width)
        .webp({ quality: 92, smartSubsample: true })
        .toFile(preview.src);
    }
  }
}

async function publish() {
  const root = load(fs.readFileSync(path.join(build, "index.html")));
  const base = new URL(root('link[rel="canonical"]').attr("href"));
  const sitemap = load(fs.readFileSync(path.join(build, "sitemap.xml")), {
    xml: true,
  });
  const pages = sitemap("loc")
    .map((_, loc) => new URL(sitemap(loc).text()))
    .get()
    .map((url) => readPage(url, base))
    .toSorted((a, b) => a.relative.localeCompare(b.relative));
  const index = [
    "# AI Model Catalog",
    "",
    "> Look up public AI model prices, compare provider capabilities and check retirement dates.",
    "",
    "## Resources",
    "",
    "- [Catalog OpenAPI schema](" +
      new URL("openapi.json", base) +
      "): Query fields, responses and error codes.",
    "- [Complete documentation](" +
      new URL("llms-full.txt", base) +
      "): All guides and operation pages in Markdown.",
  ];
  index.push(
    "",
    "## Guides",
    "",
    ...pages
      .filter((page) => !page.relative.startsWith("api-reference/"))
      .map(indexEntry),
  );
  const byPath = new Map(pages.map((page) => ["/" + page.relative, page]));
  index.push(
    "",
    "## API reference",
    "",
    indexEntry(byPath.get("/api-reference/")),
  );
  for (const [name, group] of Object.entries(groups)) {
    index.push(
      "",
      "### " + name,
      "",
      ...group.map(({ url }) => indexEntry(byPath.get(url))),
    );
  }
  const write = (name, value) =>
    fs.writeFileSync(path.join(build, name), value + "\n");
  write("llms.txt", index.join("\n"));
  write(
    "llms-full.txt",
    pages
      .map((page) => page.text + "\nSource: " + page.url)
      .join("\n\n---\n\n"),
  );
  inlineStyles(base);
  await buildThumbnails();
  const manifest = JSON.stringify(catalog(base), null, 2);
  write("ard.json", manifest);
  write("ai-catalog.json", manifest);
  write(
    "robots.txt",
    "User-agent: *\nAllow: " +
      base.pathname +
      "\n\nSitemap: " +
      new URL("sitemap.xml", base),
  );
}

publish().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
