import React from "react";
import { contact, type PolicyProps } from "./links";

export function Terms({ links, Heading = "h2" }: PolicyProps) {
  return (
    <>
      <p>Last updated 1 January 2027</p>
      <p>
        WardnAI operates the{" "}
        <a href="https://models.wardnai.dev/">AI Model Catalog</a>, its{" "}
        <a href="https://models-api.wardnai.dev/openapi.json">API</a>, MCP
        server, WebMCP tools and documentation on <code>wardnai.dev</code>. By
        using these hosted services, you agree to these terms.
      </p>
      <Heading id="personal-use">Personal use</Heading>
      <p>
        You can use the hosted API, MCP server and WebMCP tools{" "}
        <strong>free of charge for personal, non-commercial purposes</strong>.
        This includes comparing models for your own use, learning how an
        integration works and running a personal project without a business
        purpose. The same rules apply when an agent makes requests for you.
      </p>
      <Heading id="commercial-access">Commercial access</Heading>
      <p>
        <strong>
          Commercial use of any hosted API endpoint, MCP server or WebMCP tool
          requires a paid agreement before you start.
        </strong>{" "}
        Email <a href={"mailto:" + contact}>{contact}</a> with your intended use
        and expected request volume to arrange pricing and written
        authorization.
      </p>
      <p>
        Commercial use includes running an internal tool for an employer, doing
        work for a client, syncing a business gateway, powering a product or
        redistributing catalog data as part of a commercial service. This
        applies even if you offer the product for free or the endpoint accepts
        requests without a key.
      </p>
      <p>
        Your written agreement sets the fees, permitted use and any specific
        limits. If you are unsure whether your use qualifies, contact WardnAI
        before you connect.
      </p>
      <Heading id="fair-use-and-permanent-bans">
        Fair use and permanent bans
      </Heading>
      <ul>
        <li>
          Respect <a href={links.limits}>request limits</a> and retry
          instructions. Avoid requests that disrupt the service or other users.
        </li>
        <li>
          Do not bypass limits, access controls or bans by rotating addresses,
          clients or identities.
        </li>
        <li>
          Do not submit credentials, confidential material or personal data in
          model searches or tool arguments.
        </li>
      </ul>
      <p>
        <strong>
          A confirmed violation of these terms results in a permanent ban from
          the hosted services.
        </strong>{" "}
        This includes commercial use without a paid agreement. An ordinary{" "}
        <code>429 Too Many Requests</code> response is a temporary rate limit.
        Follow the <code>Retry-After</code> header. If you believe a ban was
        applied in error, email <a href={"mailto:" + contact}>{contact}</a> with
        the time and request ID, if available.
      </p>
      <Heading id="software-and-provider-data">
        Software and provider data
      </Heading>
      <p>
        The source code remains available under the{" "}
        <a href="https://github.com/abhi1693/ai-model-catalog/blob/master/LICENSE">
          MIT license
        </a>
        . You may self-host it, including for commercial purposes, under that
        license. If your installation calls the hosted services, these terms
        apply to those calls.
      </p>
      <p>
        Providers and other sources retain their rights in their names, models
        and data. Check the relevant source terms before reusing or
        redistributing data. A listing gives you no access to a model or a
        provider account.
      </p>
      <Heading id="accuracy-and-availability">
        Accuracy and availability
      </Heading>
      <p>
        Prices, estimates, capabilities and retirement dates can be incomplete,
        stale or incorrect. Verify them with the provider before making
        purchasing, billing or routing decisions. The hosted services are
        provided as available, without a guarantee of accuracy or uninterrupted
        access. Any mandatory rights you have under applicable law remain in
        place.
      </p>
      <Heading id="privacy-and-updates">Privacy and updates</Heading>
      <p>
        Read the <a href={links.privacy}>Privacy Policy</a> and{" "}
        <a href={links.cookies}>Cookie Policy</a> for details about requests and
        optional analytics. Changes to these terms will appear here with a
        revised date. For questions, contact{" "}
        <a href={"mailto:" + contact}>WardnAI</a>.
      </p>
    </>
  );
}
