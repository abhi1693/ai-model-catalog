import Link from "next/link";
import { Braces } from "lucide-react";
import { getGetCatalogUrl } from "../api/catalog";

const pages = {
  Models: "/",
  Providers: "/providers",
  Deprecations: "/deprecations",
};

export type Section = keyof typeof pages;
export function SiteHeader({
  section,
  apiOrigin,
}: {
  section: Section;
  apiOrigin: string;
}) {
  return (
    <header>
      <div className="wrap">
        <Link className="brand" href="/">
          <img src="/icon.svg" width="38" height="38" alt="" />
          AI Model Catalog
        </Link>
        <nav>
          {Object.entries(pages).map(([name, href]) => (
            <Link
              href={href}
              key={name}
              aria-current={section === name ? "page" : undefined}
            >
              {name}
            </Link>
          ))}
        </nav>
        <div className="links">
          <a href={apiOrigin + getGetCatalogUrl()} aria-label="Catalog JSON">
            <Braces size={17} />
            <span>JSON</span>
          </a>
          <a
            href="https://github.com/abhi1693/ai-model-catalog"
            aria-label="GitHub"
          >
            <span className="logo github" />
            <span>GitHub</span>
          </a>
        </div>
      </div>
    </header>
  );
}
