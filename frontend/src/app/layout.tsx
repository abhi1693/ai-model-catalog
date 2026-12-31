import localFont from "next/font/local";
import { consoleSettings } from "../api/console";
import { publicApiOrigin } from "../api/endpoints";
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
        {container && /^GTM-[A-Z0-9]+$/.test(container) && (
          <>
            <script
              async
              src={"https://www.googletagmanager.com/gtm.js?id=" + container}
            />
            <script>{`window.dataLayer = window.dataLayer || [];
function gtag(){dataLayer.push(arguments);}
gtag('js', new Date());`}</script>
          </>
        )}
        <link rel="help" href={docsUrl(site)} />
        <link
          rel="service-desc"
          type="application/json"
          href={api + "/openapi.json"}
        />
      </head>
      <body>
        <Queries>{children}</Queries>
      </body>
    </html>
  );
}
