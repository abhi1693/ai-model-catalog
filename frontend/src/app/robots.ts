import type { MetadataRoute } from "next";
import { origin } from "../catalog/site";

export default async function robots(): Promise<MetadataRoute.Robots> {
  return {
    rules: { userAgent: "*", allow: "/" },
    sitemap: (await origin()) + "/sitemap.xml",
  };
}
