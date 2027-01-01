import { Terms } from "./terms";
import { Privacy } from "./privacy";
import { Cookies } from "./cookies";

export const policies = [
  {
    slug: "terms",
    title: "Terms and Conditions",
    description:
      "When personal use is free, how to arrange commercial access and which rules apply to the hosted API, MCP server and WebMCP tools.",
    Content: Terms,
  },
  {
    slug: "privacy",
    title: "Privacy Policy",
    description:
      "What the hosted AI Model Catalog processes when you browse, call the API, use an agent or contact the operator.",
    Content: Privacy,
  },
  {
    slug: "cookies",
    title: "Cookie Policy",
    description:
      "Choose whether to allow analytics cookies on the catalog and documentation, and see what each site saves in your browser.",
    Content: Cookies,
  },
];
