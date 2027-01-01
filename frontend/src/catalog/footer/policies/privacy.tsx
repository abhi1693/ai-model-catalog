import React from "react";
import { contact, type PolicyProps } from "./links";

export function Privacy({ links, Heading = "h2" }: PolicyProps) {
  return (
    <>
      <p>Last updated 1 January 2027</p>
      <p>
        WardnAI operates the AI Model Catalog website, documentation, API, MCP
        server and WebMCP tools on <code>wardnai.dev</code>. For privacy
        questions or requests, email <a href={"mailto:" + contact}>{contact}</a>
        . If you use a separately hosted installation, ask its operator how it
        handles your data.
      </p>
      <Heading id="what-the-service-processes">
        What the service processes
      </Heading>
      <ul>
        <li>
          <strong>Requests.</strong> The service receives your IP address,
          request headers and the URL or tool arguments needed to answer your
          request. These can include search terms, filters, provider and model
          IDs, workload quantities and dates. An estimate uses quantities such
          as token counts. It does not require a prompt or run inference.
        </li>
        <li>
          <strong>Diagnostics and abuse prevention.</strong> The API records
          information such as the request ID, method, route pattern, response
          status, size, timing and error category. It may receive a country code
          from a trusted proxy. Rate limits use a hash derived from your IP
          address or IPv6 network. These records help diagnose failures, manage
          capacity, investigate abuse and enforce the{" "}
          <a href={links.terms}>Terms and Conditions</a>.
        </li>
        <li>
          <strong>Email and agreements.</strong> When you write to WardnAI, your
          address, message and any details you provide are used to answer your
          request, arrange commercial access or manage the resulting agreement.
        </li>
        <li>
          <strong>Optional analytics.</strong> If you allow analytics, the site
          loads Google Tag Manager. Analytics tags may send Google page URLs,
          referrers, browser and device information, IP addresses, interactions
          and cookie identifiers to measure how visitors use the site. You can
          decline and keep using the catalog. See the{" "}
          <a href={links.cookies}>Cookie Policy</a>.
        </li>
      </ul>
      <p>
        Keep secrets, prompts, personal information and provider keys out of
        searches and tool calls. URLs can appear in browser history, shared
        links and infrastructure logs. An agent or MCP client can also receive
        the arguments and results of tool calls. Check that client's privacy
        settings before connecting it.
      </p>
      <Heading id="purposes-and-recipients">Purposes and recipients</Heading>
      <p>
        WardnAI processes requests to provide the service, takes steps to enter
        into and perform agreements, and has a legitimate interest in keeping
        the service reliable and preventing abuse. Optional analytics relies on
        your consent. Some records may also be needed to comply with legal
        obligations.
      </p>
      <p>
        Hosting, network security, monitoring and email providers may process
        data to deliver these functions. Google receives analytics data only if
        you opt in on that site. Read{" "}
        <a href="https://policies.google.com/technologies/partner-sites">
          how Google uses data from partner sites
        </a>
        . Service providers may process data in other countries. Contact WardnAI
        for details about the providers and safeguards that apply to your
        request.
      </p>
      <p>
        Information may also be disclosed when required by law or to investigate
        abuse and protect the service and its users. When you follow a link to a
        model provider or another site, its own privacy policy applies.
      </p>
      <Heading id="retention">Retention</Heading>
      <p>
        The API keeps short-lived rate-limit counters and caches some responses
        to avoid repeating work. Diagnostic records are kept for as long as
        needed to resolve faults, investigate abuse and maintain security.
        Records needed to enforce a permanent ban may be kept for the duration
        of that ban.
      </p>
      <p>
        Correspondence and agreement records are kept as needed to handle the
        request or agreement, resolve disputes and meet legal or accounting
        obligations. Browser storage and analytics cookies have separate
        lifetimes, described in the <a href={links.cookies}>Cookie Policy</a>.
      </p>
      <Heading id="your-choices-and-rights">Your choices and rights</Heading>
      <p>
        Use <strong>Cookie settings</strong> in the footer of each site to
        change your analytics choice where analytics is available. Withdrawing
        consent stops future analytics on that site. It does not undo processing
        that already took place.
      </p>
      <p>
        Depending on where you live, you may have rights to access, correct,
        delete or obtain a copy of your data, restrict or object to processing,
        or complain to a data protection authority. Email{" "}
        <a href={"mailto:" + contact}>{contact}</a> with the site, approximate
        time and request ID if available. WardnAI may need to verify your
        request. Please leave out passwords and API keys.
      </p>
      <p>Changes to this policy will appear here with a revised date.</p>
    </>
  );
}
