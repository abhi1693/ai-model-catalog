import type { ComponentType } from "react";

export const contact = "desk.abhimanyu@gmail.com";

export function policyLinks(docsRoot: string, site: "catalog" | "docs") {
  const path = (slug: string) =>
    site === "docs" ? docsRoot + "legal/" + slug + "/" : "/legal/" + slug;
  return {
    terms: path("terms"),
    privacy: path("privacy"),
    cookies: path("cookies"),
    limits: docsRoot + "self-hosting/#limit-api-requests",
  };
}

export type PolicyProps = {
  links: ReturnType<typeof policyLinks>;
  Heading?: "h2" | ComponentType<{ id: string; children: string }>;
};
