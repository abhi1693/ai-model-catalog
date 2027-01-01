import React from "react";
import useOption from "../useOption";
import Link from "@docusaurus/Link";
import useBaseUrl from "@docusaurus/useBaseUrl";
import { useCatalog } from "../server";
import { RequestExample, ResponseExample } from "./Operation";
import models from "@site/content/operations/getModel.json";
import groups from "@site/content/operations/groups.json";

export default function Overview() {
  const download = useBaseUrl("/openapi.json");
  const { origin } = useCatalog();
  const [status, setStatus] = useOption(
    "status",
    Object.keys(models.responses),
    "200",
  );
  return (
    <div className="api-operation">
      <div className="api-doc">
        <header>
          <h1>API Reference</h1>
          <p>
            Use the public JSON API without an API key. Start with{" "}
            <Link to="/api-reference/models/get-model/">GET /v1/model</Link> to
            read the price and limits for one provider listing.
          </p>
          <p>
            Personal use of the hosted API is free. Commercial use requires a{" "}
            <Link to="/legal/terms/">paid agreement</Link> before you start.
          </p>
          <div className="api-path">
            <strong>Base URL</strong>
            <code>
              <span>{origin}</span>
            </code>
          </div>
        </header>
        <div className="api-input">
          <section>
            <h2>Reading a response</h2>
            <p>
              Use <code>provider</code> and <code>upstream_id</code> together.
              Check the source timestamp before using a rate. The examples show
              selected fields. Choose a language above a request to copy a
              runnable example.
            </p>
            <p>
              Use <strong>Try it</strong> for a live response. Leave optional
              fields blank to use the API defaults. Enter times in UTC and
              repeated values on separate lines. For large downloads, use
              <strong> Open</strong> to get the full file.
            </p>
            <p>
              If you receive <code>429 Too Many Requests</code>, wait at least
              the number of seconds in <code>Retry-After</code> before sending
              another request.
            </p>
            <a href={download} download>
              Download OpenAPI schema
            </a>
          </section>
          <section>
            <h2>Endpoints</h2>
            <dl className="api-headers api-index">
              {Object.entries(groups).map(([label, operations]) => (
                <div key={label}>
                  <dt>{label}</dt>
                  <dd>
                    {operations.map(({ url, title }) => (
                      <Link key={url} to={url}>
                        {title}
                      </Link>
                    ))}
                  </dd>
                </div>
              ))}
            </dl>
          </section>
        </div>
      </div>
      <div className="api-examples">
        <RequestExample data={models} origin={origin} />
        <ResponseExample
          codes={Object.keys(models.responses)}
          status={status}
          select={setStatus}
          response={models.responses[status]}
        />
      </div>
    </div>
  );
}
