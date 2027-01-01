const { themes } = require("prism-react-renderer");

const { url, baseUrl, apiOrigin, siteOrigin } = require("./site.cjs");
const { changelog, releaseHistory } = require("./src/releases");
const repository = "https://github.com/abhi1693/ai-model-catalog";
const container = process.env.DOCS_GTM_ID;

require("./src/openapi/generate")();

const docs = {
  path: "content",
  routeBasePath: "/",
  sidebarPath: "./sidebars.js",
};

/** @type {import('@docusaurus/types').Config} */
const config = {
  title: "AI Model Catalog",
  tagline: "Model prices, capabilities and retirement dates by provider",
  customFields: {
    apiOrigin,
    siteOrigin,
    analyticsContainer:
      container && /^GTM-[A-Z0-9]+$/.test(container) ? container : null,
  },
  url,
  baseUrl,
  trailingSlash: true,
  favicon: "wardn-ai.svg",
  onBrokenLinks: "throw",
  onBrokenAnchors: "throw",
  markdown: {
    format: "detect",
    hooks: { onBrokenMarkdownLinks: "throw" },
  },
  plugins: [
    function requestStyles() {
      return {
        name: "request-styles",
        configureWebpack(config, isServer) {
          if (isServer || config.mode !== "production") return {};
          // Docusaurus normally merges even lazy CSS into the main bundle.
          // The dialog owns these rules and loads them with its async chunk.
          return {
            optimization: {
              splitChunks: {
                cacheGroups: {
                  requestFields: {
                    name: "try-it",
                    type: "css/mini-extract",
                    test: /[\\/](?:TryIt\.module|try-controls|fields)\.css$/,
                    chunks: "async",
                    enforce: true,
                    priority: 60,
                  },
                },
              },
            },
          };
        },
      };
    },
  ],
  presets: [
    [
      "classic",
      {
        blog: false,
        sitemap: { ignorePatterns: [baseUrl + "search/**"] },
        docs,
        theme: { customCss: "./src/css/custom.css" },
      },
    ],
  ],
  themes: [
    [
      "@easyops-cn/docusaurus-search-local",
      {
        indexBlog: false,
        docsRouteBasePath: "/",
      },
    ],
  ],
  themeConfig: {
    image: "docs-card.png",
    metadata: [
      { property: "og:image:width", content: "1200" },
      { property: "og:image:height", content: "630" },
      {
        property: "og:image:alt",
        content: "AI Model Catalog documentation by Wardn AI",
      },
      {
        name: "twitter:image:alt",
        content: "AI Model Catalog documentation by Wardn AI",
      },
    ],
    colorMode: { respectPrefersColorScheme: true },
    navbar: {
      title: "AI Model Catalog",
      logo: { alt: "", src: "wardn-ai.svg" },
      items: [
        {
          type: "docSidebar",
          sidebarId: "documentation",
          label: "Documentation",
          className: "nav-docs",
          position: "left",
        },
        {
          type: "docSidebar",
          sidebarId: "apiReference",
          label: "API Reference",
          className: "nav-api-reference",
          position: "left",
        },
        { type: "custom-catalog", position: "right" },
        { type: "search", position: "right" },
        {
          href: repository,
          label: "GitHub",
          "aria-label": "GitHub",
          className: "nav-github",
          position: "right",
        },
      ],
    },
    prism: {
      theme: themes.github,
      darkTheme: themes.dracula,
      additionalLanguages: [
        "bash",
        "python",
        "typescript",
        "java",
        "csharp",
        "php",
        "ruby",
      ],
    },
  },
};

module.exports = async () => {
  const releases = await releaseHistory(process.env);
  docs.beforeDefaultRemarkPlugins = [[changelog, { releases }]];
  return config;
};
