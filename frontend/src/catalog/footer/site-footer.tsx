"use client";

import React from "react";
import { useAnalyticsConsent } from "./analytics-consent";
import { contact, policyLinks } from "./policies/links";
import "./footer.css";

type FooterProps = {
  docsRoot: string;
  site: "catalog" | "docs";
  container?: string;
  logo: React.ReactNode;
};

export function SiteFooter({ docsRoot, site, container, logo }: FooterProps) {
  const links = policyLinks(docsRoot, site);
  const docsLink =
    site === "catalog" ? { target: "_blank", rel: "noreferrer" } : {};
  const { settings, prompt } = useAnalyticsConsent({
    container,
    site,
    policy: links.cookies,
  });

  return (
    <>
      <footer className="catalog-footer">
        <div className="footer-identity">
          <div className="footer-brand">{logo} WardnAI</div>
          <p>
            Compare AI model prices, capabilities and retirement dates across
            providers.
          </p>
        </div>
        <div>
          <h2>Resources</h2>
          <a href={docsRoot} {...docsLink}>
            Quick Start
          </a>
          <a href={docsRoot + "api-reference/"} {...docsLink}>
            API Reference
          </a>
          <a href={docsRoot + "agents/"} {...docsLink}>
            Agents and MCP
          </a>
          <a
            href="https://github.com/abhi1693/ai-model-catalog"
            target="_blank"
            rel="noreferrer"
          >
            GitHub
          </a>
        </div>
        <div>
          <h2>Legal</h2>
          <a href={links.terms}>Terms and Conditions</a>
          <a href={links.privacy}>Privacy Policy</a>
          <a href={links.cookies}>Cookie Policy</a>
          {settings}
        </div>
        <div className="footer-contact">
          <h2>Contact</h2>
          <p>For paid commercial access or privacy questions, email us.</p>
          <a href={"mailto:" + contact}>{contact}</a>
        </div>
      </footer>
      {prompt}
    </>
  );
}
