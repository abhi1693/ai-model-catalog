import React, { lazy, Suspense, useSyncExternalStore } from "react";
import useOption, { useDialogOption, useExpansion } from "../useOption";
import CodeBlock from "@theme/CodeBlock";

import { useCatalog } from "../server";
import { constraints, fieldGroups, typeName } from "./schema";
import { clients, example } from "./examples";
import ChoiceMenu from "./ChoiceMenu";
import "./reference.css";

const TryIt = lazy(() => import("./TryIt"));

function Detail({ field, summary, children }) {
  const { open, toggle } = useExpansion(field);
  return (
    <details open={open}>
      <summary onClick={toggle}>{summary}</summary>
      {children}
    </details>
  );
}

function Values({ schema, path }) {
  const variants = schema.anyOf ?? [schema];
  const values = variants.flatMap((item) => item.enum ?? []);
  const patterns = variants.flatMap((item) =>
    item.pattern ? [item.pattern] : [],
  );
  if (!values.length && !patterns.length) return null;
  const choices = (
    <div className="api-values">
      {values.map((value) => (
        <code key={value}>{value}</code>
      ))}
    </div>
  );
  return (
    <>
      {values.length > 5 ? (
        <Detail
          field={path + ".values"}
          summary={"Allowed values (" + values.length + ")"}
        >
          {choices}
        </Detail>
      ) : (
        choices
      )}
      {patterns.map((pattern, index) => (
        <Detail
          key={pattern}
          field={path + ".pattern" + index}
          summary="Validation pattern"
        >
          <code>{pattern}</code>
        </Detail>
      ))}
    </>
  );
}

function Attributes({ groups, path }) {
  if (groups.length === 1)
    return <Fields items={groups[0].items} path={path} />;
  return groups.map(({ title, description, items }, index) => {
    const label = title || "Option " + (index + 1);
    return (
      <section className="api-variant" aria-label={label} key={label}>
        <strong>{label}</strong>
        {description && <div>{description}</div>}
        <Fields items={items} path={path + "." + label} />
      </section>
    );
  });
}

function Fields({ items, path }) {
  return (
    <dl className="api-fields">
      {items.map(({ name, schema: s, required, description }) => {
        const nested = fieldGroups(s);
        const key = path + "." + name;
        const limits = constraints(s);
        return (
          <div key={name}>
            <dt>
              <code>{name}</code> <span>{typeName(s)}</span>{" "}
              {required && <strong>Required</strong>}
            </dt>
            <dd>
              {description || s.description}
              {limits && <div className="api-limits">{limits}</div>}
              <Values schema={s} path={key} />
              {!!nested.length && (
                <Detail
                  field={key}
                  summary={
                    <>
                      <span>Show child attributes</span>
                      <span>Hide child attributes</span>
                    </>
                  }
                >
                  <Attributes groups={nested} path={key} />
                </Detail>
              )}
            </dd>
          </div>
        );
      })}
    </dl>
  );
}

function Shape({ content, status, showFormat = true }) {
  return Object.entries(content ?? {}).map(([mime, media]) => {
    const schema = media.schema ?? {};
    const groups = fieldGroups(schema);
    return (
      <div key={mime}>
        {showFormat && <code>{mime}</code>}
        {groups.length ? (
          <Attributes
            groups={groups}
            path={"response." + status + "." + mime}
          />
        ) : (
          media.schema && <p>{typeName(media.schema)}</p>
        )}
      </div>
    );
  });
}

function ResponseDetails({ codes, status, select, response }) {
  const formats = Object.keys(response.content ?? {});
  return (
    <section aria-label="Response" className="response-details">
      <header>
        <h2>Response</h2>
        <ChoiceMenu
          id="api-response-status"
          label="Response status"
          value={status}
          options={codes}
          onChange={select}
        />
        {formats.length === 1 && <code>{formats[0]}</code>}
      </header>
      {response.description !== "Successful response" && (
        <p>{response.description}</p>
      )}
      {response.headers && (
        <>
          <h3>Response headers</h3>
          <Fields
            path={"headers." + status}
            items={Object.entries(response.headers).map(([name, h]) => ({
              name,
              ...h,
            }))}
          />
        </>
      )}
      <Shape
        key={status}
        status={status}
        content={response.content}
        showFormat={formats.length > 1}
      />
    </section>
  );
}

export function ResponseExample({ codes, status, select, response }) {
  const json = response.content?.["application/json"];
  const rss = response.content?.["application/rss+xml"];
  const tabs = (
    <fieldset className="api-status" aria-label="Response status">
      {codes.map((code) => (
        <button
          key={code}
          aria-pressed={status === code}
          onClick={() => select(code)}
        >
          {code}
        </button>
      ))}
    </fieldset>
  );
  return (
    <section aria-label="Response example" className="response-example">
      {status === "200" && <small>Example response · selected fields</small>}
      {rss?.example ? (
        <CodeBlock language="xml" title={tabs}>
          {rss.example}
        </CodeBlock>
      ) : json?.example ? (
        <CodeBlock language="json" title={tabs}>
          {JSON.stringify(json.example, null, 2)}
        </CodeBlock>
      ) : (
        <div className="response-other">
          {tabs}
          <p>{response.description}</p>
        </div>
      )}
    </section>
  );
}

const languageKey = "ai-model-catalog.docs.requestLanguage";

function subscribeLanguage(listener) {
  window.addEventListener("storage", listener);
  return () => window.removeEventListener("storage", listener);
}

function savedLanguage() {
  try {
    const saved = localStorage.getItem(languageKey);
    if (Object.hasOwn(clients, saved)) return saved;
  } catch {
    // Storage is optional.
  }
  return "cURL";
}

export function RequestExample({ data, origin }) {
  const dialog = useDialogOption("try", "true");
  const saved = useSyncExternalStore(
    subscribeLanguage,
    savedLanguage,
    () => "cURL",
  );
  const [language, setLanguage] = useOption(
    "language",
    Object.keys(clients),
    saved,
  );
  function choose(value) {
    setLanguage(value);
    try {
      localStorage.setItem(languageKey, value);
    } catch {
      // Keep the current selection even when storage is disabled.
    }
  }
  const { syntax, code } = example(language, data, origin);
  return (
    <div className="api-request">
      <CodeBlock
        language={syntax}
        title={
          <>
            <span className="request-label">Request</span>
            <button
              type="button"
              aria-haspopup="dialog"
              className="api-try"
              ref={dialog.trigger}
              onClick={dialog.show}
            >
              Try it
            </button>
            <ChoiceMenu
              id="api-language"
              label="Request language"
              value={language}
              options={Object.keys(clients)}
              onChange={choose}
            />
          </>
        }
      >
        {code}
      </CodeBlock>
      {dialog.open && (
        <Suspense fallback={<output>Loading request form…</output>}>
          <TryIt
            key={origin}
            data={data}
            origin={origin}
            onClose={dialog.close}
          />
        </Suspense>
      )}
    </div>
  );
}

export default function Operation({ data }) {
  return <OperationPage key={data.operationId} data={data} />;
}

function OperationPage({ data }) {
  const { origin } = useCatalog();
  const {
    title,
    method,
    route,
    description,
    parameters = [],
    responses,
  } = data;
  const codes = Object.keys(responses);
  const [status, setStatus] = useOption("status", codes, codes[0]);
  const selection = {
    codes,
    status,
    select: setStatus,
    response: responses[status],
  };

  return (
    <div className="api-operation">
      <header>
        <h1>{title}</h1>
        {description && <p>{description}</p>}
        <div className="api-path">
          <span className={"verb operation-" + method}>{method}</span>{" "}
          <code>
            <span>{origin}</span>
            {route
              .split("/")
              .slice(1)
              .map((part, index, segments) => (
                <React.Fragment key={segments.slice(0, index + 1).join("/")}>
                  <wbr />/{part}
                </React.Fragment>
              ))}
          </code>
        </div>
      </header>
      <div className="api-examples">
        <RequestExample data={data} origin={origin} />
        <ResponseExample {...selection} />
      </div>
      <div className="api-input">
        {["path", "query"].map((location) => {
          const items = parameters.filter((p) => p.in === location);
          return (
            items.length > 0 && (
              <section key={location}>
                <h2>
                  {location[0].toUpperCase() + location.slice(1)} parameters
                </h2>
                <Fields items={items} path={location} />
              </section>
            )
          );
        })}
        <ResponseDetails {...selection} />
      </div>
    </div>
  );
}
