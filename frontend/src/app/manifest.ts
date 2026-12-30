import type { MetadataRoute } from "next";
export default function manifest(): MetadataRoute.Manifest {
  return {
    name: "AI Model Catalog",
    short_name: "Model Catalog",
    description:
      "Compare token prices, capabilities, limits and lifecycle across model providers.",
    start_url: "/",
    display: "standalone",
    background_color: "#ffffff",
    theme_color: "#5638d5",
    icons: [{ src: "/icon.svg", sizes: "any", type: "image/svg+xml" }],
  };
}
