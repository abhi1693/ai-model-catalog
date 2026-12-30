import React from "react";
import useDocusaurusContext from "@docusaurus/useDocusaurusContext";
import useIsBrowser from "@docusaurus/useIsBrowser";

// Compose publishes all three services on the same machine. A phone opening
// the docs over Wi-Fi must contact that machine, not its own loopback address.
function previewOrigin(origin, inBrowser) {
  const url = new URL(origin);
  if (inBrowser && url.hostname === "localhost")
    url.hostname = window.location.hostname;
  return url.origin;
}

export function useCatalog() {
  const {
    siteConfig: {
      customFields: { apiOrigin, siteOrigin },
    },
  } = useDocusaurusContext();
  const inBrowser = useIsBrowser();
  return {
    origin: previewOrigin(apiOrigin, inBrowser),
    site: previewOrigin(siteOrigin, inBrowser),
  };
}

export function ServerUrl({ path }) {
  const { origin } = useCatalog();
  return (
    <code>
      {origin}
      {path}
    </code>
  );
}

export function CatalogLink({ children, path = "/", className }) {
  const { site } = useCatalog();
  return (
    <a className={className} href={site + path}>
      {children}
    </a>
  );
}
