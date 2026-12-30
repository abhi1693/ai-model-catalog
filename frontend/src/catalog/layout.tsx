import type { ReactNode } from "react";
import { PageLayout } from "../ui/templates/page-layout";
import { Braces } from "lucide-react";
import { getGetCatalogUrl } from "../api/catalog";

const pages = {
  Models: "/",
  Providers: "/providers",
  Deprecations: "/deprecations",
};

export type Section = keyof typeof pages;

const navigation = Object.entries(pages).map(([name, href]) => ({
  name,
  href,
}));

export function CatalogLayout({
  section,
  apiOrigin,
  standalone,
  children,
}: {
  section: Section;
  apiOrigin: string;
  standalone?: boolean;
  children: ReactNode;
}) {
  return (
    <PageLayout
      standalone={standalone}
      header={{
        current: section,
        navigation,
        brand: (
          <>
            <img src="/icon.svg" width="38" height="38" alt="" />
            AI Model Catalog
          </>
        ),
        actions: (
          <>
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
          </>
        ),
      }}
    >
      {children}
    </PageLayout>
  );
}
