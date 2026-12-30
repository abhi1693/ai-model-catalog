import localFont from "next/font/local";
import { publicApiOrigin } from "../api/endpoints";
import { origin } from "../catalog/site";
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
  const api = publicApiOrigin(await origin());
  return (
    <html lang="en" className={inter.variable} data-api-origin={api}>
      <head>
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
