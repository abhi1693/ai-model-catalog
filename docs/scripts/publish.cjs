const fs = require("node:fs");
const path = require("node:path");
const { load } = require("cheerio");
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
  $("[role=tablist]").each((_, list) => {
    const names = $(list)
      .find("[role=tab]")
      .map((_, tab) => $(tab).text())
      .get();
    $(list)
      .next()
      .children("[role=tabpanel]")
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

function publish() {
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
  write("ai-catalog.json", JSON.stringify(catalog(base), null, 2));
  write(
    "robots.txt",
    "User-agent: *\nAllow: " +
      base.pathname +
      "\n\nSitemap: " +
      new URL("sitemap.xml", base),
  );
}

publish();
