"use client";

import React, { useEffect, useRef, useState } from "react";

declare global {
  interface Window {
    dataLayer?: unknown[];
    gtag?: (...args: unknown[]) => void;
  }
}

type Choice = "allow" | "decline";
type AnalyticsProps = {
  container?: string;
  policy: string;
  site: "catalog" | "docs";
};

// Docusaurus minifies inline scripts in the published HTML. Keep this
// static script out of React's text nodes. The key is a separate attribute.
const hideSavedNotice = {
  __html: `
  try {
    const key = document.currentScript.dataset.choiceKey;
    if (["allow", "decline"].includes(localStorage.getItem(key))) {
      const style = document.createElement("style");
      style.textContent = ".analytics-prompt[inert] { display: none }";
      document.head.appendChild(style);
    }
  } catch {}
`,
};

function savedChoice(key: string) {
  try {
    const value = localStorage.getItem(key);
    if (value === "allow" || value === "decline") return value;
  } catch {
    // Private browsing can deny even read access.
  }
  return null;
}

function updateAnalytics(container: string, choice: Choice | null) {
  const loaded = document.getElementById("catalog-gtm");
  if (choice !== "allow") {
    // Removing the script alone would leave its tags and listeners running.
    if (loaded) window.location.reload();
    return;
  }
  if (loaded) return;
  window.dataLayer ??= [];
  window.gtag = function () {
    window.dataLayer?.push(arguments);
  };
  window.gtag("js", new Date());
  const script = document.createElement("script");
  script.id = "catalog-gtm";
  script.async = true;
  script.src = "https://www.googletagmanager.com/gtm.js?id=" + container;
  document.head.appendChild(script);
}

export function useAnalyticsConsent({
  container,
  policy,
  site,
}: AnalyticsProps) {
  const storageKey = `ai-model-catalog.${site}.analytics.v1.${container}`;
  const [choice, setChoice] = useState<Choice | null>();
  const [open, setOpen] = useState(false);
  const initialNotice = !!container && choice === undefined;
  const settings = useRef<HTMLButtonElement>(null);
  const panel = useRef<HTMLElement>(null);
  const fromSettings = useRef(false);

  useEffect(() => {
    if (!container) return;
    const id = container;
    function syncChoice() {
      const saved = savedChoice(storageKey);
      setChoice(saved);
      setOpen(saved === null);
      updateAnalytics(id, saved);
    }
    function onStorage(event: StorageEvent) {
      if (event.key === storageKey || event.key === null) syncChoice();
    }
    function onPageShow(event: PageTransitionEvent) {
      if (event.persisted) syncChoice();
    }
    syncChoice();
    window.addEventListener("storage", onStorage);
    window.addEventListener("pageshow", onPageShow);
    return () => {
      window.removeEventListener("storage", onStorage);
      window.removeEventListener("pageshow", onPageShow);
    };
  }, [container, storageKey]);

  useEffect(() => {
    if (!open) return;
    if (fromSettings.current) panel.current?.focus();
    function dismiss(event: KeyboardEvent) {
      if (
        event.key === "Escape" &&
        (document.activeElement === document.body ||
          panel.current?.contains(document.activeElement))
      )
        close();
    }
    document.addEventListener("keydown", dismiss);
    return () => document.removeEventListener("keydown", dismiss);
  }, [open]);

  function close() {
    setOpen(false);
    if (fromSettings.current) settings.current?.focus();
    fromSettings.current = false;
  }

  function choose(next: Choice) {
    if (!container) return;
    try {
      // A full quota can reject the longer "decline" value. Discard any
      // earlier grant first so reloading can never reuse it in that case.
      if (next === "decline") localStorage.removeItem(storageKey);
      localStorage.setItem(storageKey, next);
    } catch {
      // The visitor's choice still applies to this document.
    }
    setChoice(next);
    close();
    updateAnalytics(container, next);
  }

  return {
    settings: choice !== undefined && (
      <button
        type="button"
        ref={settings}
        className="cookie-settings"
        aria-expanded={open}
        onClick={() => {
          fromSettings.current = true;
          if (open) panel.current?.focus();
          else setOpen(true);
        }}
      >
        Cookie settings
      </button>
    ),
    prompt: (initialNotice || open) && (
      <section
        aria-label="Analytics cookies"
        className="analytics-prompt"
        inert={initialNotice}
        ref={panel}
        tabIndex={-1}
      >
        {initialNotice && (
          // Hide the server-rendered notice before first paint for returning
          // visitors. Only the effect above can load analytics on page load.
          <script
            data-choice-key={storageKey}
            dangerouslySetInnerHTML={hideSavedNotice}
          />
        )}
        <button
          type="button"
          className="cookie-close"
          aria-label="Dismiss analytics prompt"
          onClick={close}
        >
          ×
        </button>
        <h2>
          {!choice
            ? "Allow analytics cookies?"
            : `Analytics cookies are ${choice === "allow" ? "on" : "off"}`}
        </h2>
        <p>
          These cookies help us measure site traffic.{" "}
          {choice === "allow"
            ? "Turning analytics off reloads this page. "
            : "You can change your choice in Cookie settings in the footer. "}
          <a href={policy}>Cookie Policy</a>
        </p>
        <div className="cookie-actions">
          <button type="button" onClick={() => choose("decline")}>
            Decline analytics
          </button>
          <button type="button" onClick={() => choose("allow")}>
            Allow analytics
          </button>
        </div>
      </section>
    ),
  };
}
