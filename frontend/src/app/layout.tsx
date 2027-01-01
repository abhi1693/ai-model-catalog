import localFont from "next/font/local";
import Image from "next/image";
import { consoleSettings } from "../api/console";
import { publicApiOrigin } from "../api/endpoints";
import { SiteFooter } from "../catalog/footer/site-footer";
import { docsUrl, origin } from "../catalog/site";
import { Queries } from "./queries";
import "./globals.css";
import type { ReactNode } from "react";
const inter = localFont({
  src: "../../node_modules/@fontsource-variable/inter/files/inter-latin-wght-normal.woff2",
  weight: "100 900",
  display: "optional",
  variable: "--font-inter",
});
export const metadata = {
  title: "AI Model Catalog",
  description:
    "Compare model prices, capabilities, parameters and lifecycle across AI providers.",
};
export default async function Layout({ children }: { children: ReactNode }) {
  const site = await origin();
  const api = publicApiOrigin(site);
  const { logLevel, logFormat } = consoleSettings();
  const docs = docsUrl(site);
  const container = process.env.CATALOG_GTM_ID;
  return (
    <html
      lang="en"
      className={inter.variable}
      data-api-origin={api}
      data-log-level={logLevel}
      data-log-format={logFormat}
    >
      <head>
        <link rel="help" href={docs} />
        <link
          rel="service-desc"
          type="application/json"
          href={api + "/openapi.json"}
        />
      </head>
      <body>
        <Queries>{children}</Queries>
        <SiteFooter
          site="catalog"
          docsRoot={docs}
          container={
            container && /^GTM-[A-Z0-9]+$/.test(container)
              ? container
              : undefined
          }
          logo={
            <Image unoptimized src="/icon.svg" width="34" height="34" alt="" />
          }
        />
      </body>
    </html>
  );
}
