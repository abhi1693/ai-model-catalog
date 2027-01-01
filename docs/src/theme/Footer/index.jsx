import React from "react";
import useDocusaurusContext from "@docusaurus/useDocusaurusContext";
import { SiteFooter } from "../../../../frontend/src/catalog/footer/site-footer";

export default function Footer() {
  const { siteConfig } = useDocusaurusContext();
  return (
    <SiteFooter
      site="docs"
      docsRoot={siteConfig.baseUrl}
      container={siteConfig.customFields.analyticsContainer}
      logo={
        <img
          src={siteConfig.baseUrl + "wardn-ai.svg"}
          width="34"
          height="34"
          alt=""
        />
      }
    />
  );
}
