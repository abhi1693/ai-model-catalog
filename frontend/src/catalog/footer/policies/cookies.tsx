import React from "react";
import { contact, type PolicyProps } from "./links";

export function Cookies({ links, Heading = "h2" }: PolicyProps) {
  return (
    <>
      <p>Last updated 1 January 2027</p>
      <p>
        The AI Model Catalog and documentation on <code>wardnai.dev</code> keep
        optional analytics <strong>off until you opt in</strong>. You can use
        both sites without accepting analytics cookies. WardnAI operates these
        sites.
      </p>
      <Heading id="choose-or-change-your-settings">
        Choose or change your settings
      </Heading>
      <p>
        When analytics is available, choose <strong>Allow analytics</strong> or{" "}
        <strong>Decline analytics</strong>. Closing the prompt without making a
        choice leaves analytics off on your first visit. The prompt may return
        on your next visit.
      </p>
      <p>
        To change your choice, open <strong>Cookie settings</strong> in the
        footer and choose again. Withdrawing permission reloads the page to stop
        the tags that have already loaded. To remove cookies already saved,
        clear the site's cookies in your browser.
      </p>
      <p>
        The catalog and documentation remember your choice separately for each
        browser and Google Tag Manager container. If you use both sites, set
        your preference on each. If a site has no analytics container, it has no
        analytics prompt or settings button.
      </p>
      <Heading id="browser-storage">Browser storage</Heading>
      <p>
        Cookies can travel with requests to a site. Local storage lets a site
        remember choices in your browser without sending them automatically with
        each request.
      </p>
      <ul>
        <li>
          <strong>Analytics choice.</strong> When you allow or decline
          analytics, the site saves your decision under a key beginning with{" "}
          <code>ai-model-catalog.catalog.analytics</code> or{" "}
          <code>ai-model-catalog.docs.analytics</code>. The key includes the
          consent version and container ID. A new version or container requires
          a new choice.
        </li>
        <li>
          <strong>Documentation preferences.</strong> The docs can remember the
          theme, the selected Quick Start example and the API reference language
          using <code>theme</code>, <code>docusaurus.tab.client</code> and{" "}
          <code>ai-model-catalog.docs.requestLanguage</code>.
        </li>
      </ul>
      <p>
        These preferences have no fixed expiry. You can replace them by changing
        your choices or remove them by clearing site data. If your browser
        blocks storage, your choice may last only for the current page.
      </p>
      <Heading id="security-and-optional-cookies">
        Security and optional cookies
      </Heading>
      <p>
        Network security services may use cookies to distinguish legitimate
        requests from automated abuse. For example, when Cloudflare issues a
        challenge, it may set{" "}
        <a href="https://developers.cloudflare.com/fundamentals/reference/policies-compliances/cloudflare-cookies/">
          a clearance cookie
        </a>{" "}
        to remember that the browser passed it. Security checks operate
        independently of optional analytics.
      </p>
      <p>
        After you opt in, Google Tag Manager can load analytics tags. If Google
        Analytics 4 is enabled, <code>_ga</code> distinguishes visitors and{" "}
        <code>_ga_&lt;container-id&gt;</code> maintains session information.
        Google lists a default lifetime of two years for both. Browser limits
        and tag settings can shorten or change that period. See{" "}
        <a href="https://support.google.com/analytics/answer/11397207?hl=en">
          Google's cookie reference
        </a>
        .
      </p>
      <p>
        For information about how requests and analytics data are used, read the{" "}
        <a href={links.privacy}>Privacy Policy</a>. Contact{" "}
        <a href={"mailto:" + contact}>{contact}</a> with questions. Updates to
        this policy will appear here with a revised date.
      </p>
    </>
  );
}
