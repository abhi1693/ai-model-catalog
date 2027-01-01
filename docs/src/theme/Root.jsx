import inter from "@fontsource-variable/inter/files/inter-latin-wght-normal.woff2";
import React from "react";
import Head from "@docusaurus/Head";
import { useLocation } from "@docusaurus/router";
import useBaseUrl from "@docusaurus/useBaseUrl";

export default function Root({ children }) {
  const { pathname } = useLocation();
  const manifest = useBaseUrl("ard.json");
  const catalog = useBaseUrl("ai-catalog.json");
  const schema = useBaseUrl("openapi.json");
  return (
    <>
      {process.env.NODE_ENV === "production" && (
        <Head>
          <link
            rel="preload"
            as="font"
            type="font/woff2"
            href={inter}
            crossOrigin="anonymous"
          />
          <link rel="ard" href={manifest} />
          <link rel="ai-catalog" href={catalog} />
          <link
            rel="service-desc"
            type="application/vnd.oai.openapi+json"
            href={schema}
          />
          {pathname.endsWith("/") && (
            <link
              rel="alternate"
              type="text/markdown"
              href={pathname + "index.md"}
            />
          )}
        </Head>
      )}
      {children}
    </>
  );
}
