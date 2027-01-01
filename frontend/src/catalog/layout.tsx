import Image from "next/image";
import type { ReactNode } from "react";
import { PageLayout } from "../ui/templates/page-layout";
import { BookOpen, Braces } from "lucide-react";
import { getGetCatalogUrl } from "../api/catalog";
import { publicApiOrigin } from "../api/endpoints";
import { rateLimitMessage } from "./format";
import { docsUrl } from "./site";

const pages = {
  Models: "/",
  Providers: "/providers",
  Deprecations: "/deprecations",
  Changes: "/changes",
};

export type Section = keyof typeof pages;

const navigation = Object.entries(pages).map(([name, href]) => ({
  name,
  href,
}));

export function LimitedPage({
  site,
  section,
  seconds,
}: {
  site: string;
  section: Section;
  seconds?: number;
}) {
  return (
    <CatalogLayout
      site={site}
      section={section}
      apiOrigin={publicApiOrigin(site)}
    >
      <meta name="robots" content="noindex" />
      <p className="notice" role="alert">
        {rateLimitMessage(seconds)}
      </p>
    </CatalogLayout>
  );
}

export function CatalogLayout({
  section,
  apiOrigin,
  site,
  standalone,
  children,
}: {
  section: Section | "Legal";
  apiOrigin: string;
  site: string;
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
            <Image
              unoptimized
              loading="eager"
              src="/icon.svg"
              width="38"
              height="38"
              alt=""
            />
            AI Model Catalog
          </>
        ),
        actions: (
          <>
            <a
              href={docsUrl(site)}
              target="_blank"
              rel="noreferrer"
              aria-label="Catalog docs"
              title="Catalog docs"
            >
              <BookOpen size={17} />
              <span>Docs</span>
            </a>
            <a
              href={apiOrigin + getGetCatalogUrl()}
              aria-label="Catalog JSON"
              target="_blank"
              rel="noreferrer"
            >
              <Braces size={17} />
              <span>JSON</span>
            </a>
            <a
              href="https://github.com/abhi1693/ai-model-catalog"
              target="_blank"
              rel="noreferrer"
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
