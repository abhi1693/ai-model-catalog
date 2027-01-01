import React, { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { requestUrl } from "./examples";
import styles from "./TryIt.module.css";

const previewLimit = 64 * 1024;

// Avoid downloading the entire catalog into a dialog.
async function preview(response) {
  if (!response.body) return "";
  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
  let text = "";
  try {
    while (text.length <= previewLimit) {
      const { done, value } = await reader.read();
      if (done) {
        try {
          return JSON.stringify(JSON.parse(text), null, 2);
        } catch {
          return text;
        }
      }
      text += value;
    }
    return (
      text.slice(0, previewLimit) +
      "\n… Preview truncated. Open the response for the complete file."
    );
  } finally {
    await reader.cancel();
  }
}

export default function TryIt({ origin, data, onClose }) {
  const dialog = useRef(null);
  const controller = useRef(null);
  const [result, setResult] = useState(null);
  const [pending, setPending] = useState(false);
  useEffect(() => {
    const element = dialog.current;
    element.showModal();
    return () => {
      controller.current?.abort();
      element.close();
    };
  }, []);

  async function send(event) {
    event.preventDefault();
    const inputs = Object.fromEntries(new FormData(event.currentTarget));
    for (const parameter of data.parameters) {
      const name = parameter.name;
      if (parameter.schema.type === "array")
        inputs[name] = inputs[name]
          .split("\n")
          .map((s) => s.trim())
          .filter(Boolean);
    }
    const url = requestUrl(origin, data, inputs);
    controller.current = new AbortController();
    setPending(true);
    setResult(null);
    try {
      const response = await fetch(url, {
        credentials: "omit",
        redirect: "error",
        referrerPolicy: "no-referrer",
        signal: AbortSignal.any([
          controller.current.signal,
          AbortSignal.timeout(15000),
        ]),
      });
      const text = await preview(response);
      const retryAfter =
        response.status === 429 ? response.headers.get("retry-after") : null;
      setResult({ status: response.status, text, url, retryAfter });
    } catch (error) {
      if (error.name !== "AbortError")
        setResult({
          error:
            error.name === "TimeoutError"
              ? "The server took longer than 15 seconds. Try again."
              : "Could not reach the API. Check the server address and allowed documentation origin.",
        });
    } finally {
      setPending(false);
      dialog.current
        ?.querySelector("output")
        ?.scrollIntoView({ block: "nearest" });
    }
  }

  return createPortal(
    <dialog
      className={styles.dialog}
      ref={dialog}
      aria-labelledby="try-title"
      onClose={onClose}
    >
      <form onSubmit={send}>
        <header>
          <h2 id="try-title">{data.title}</h2>
          <button
            className={styles.close}
            aria-label="Close"
            type="button"
            onClick={() => dialog.current.close()}
          />
        </header>
        <div className={styles.scroll}>
          <div className={styles.endpoint}>
            <span className="verb operation-GET">GET</span>
            <code>
              {origin}
              {data.route}
            </code>
          </div>
          <fieldset disabled={pending}>
            {data.parameters.map(({ name, required, schema }) => {
              const multiple = schema.type === "array";
              const Input = multiple ? "textarea" : "input";
              const value = data.inputs[name] ?? "";
              return (
                <label key={name}>
                  <span>
                    {name}
                    <small>
                      {required ? "Required" : "Optional"}
                      {multiple ? " · One value per line" : ""}
                    </small>
                  </span>
                  <Input
                    name={name}
                    required={required}
                    defaultValue={
                      Array.isArray(value) ? value.join("\n") : value
                    }
                    spellCheck={false}
                    autoComplete="off"
                  />
                </label>
              );
            })}
          </fieldset>
          <output className={styles.output} aria-live="polite">
            {result?.error && <p>{result.error}</p>}
            {result?.url && (
              <>
                <div>
                  <strong>HTTP {result.status}</strong>
                  <a href={result.url} target="_blank" rel="noreferrer">
                    Open response
                  </a>
                </div>
                {result.retryAfter && (
                  <small>
                    Retry-After: {result.retryAfter}{" "}
                    {result.retryAfter === "1" ? "second" : "seconds"}
                  </small>
                )}
                <pre>{result.text}</pre>
              </>
            )}
          </output>
        </div>
        <footer>
          <small>Read-only request</small>
          <button
            className="button button--primary"
            type="submit"
            disabled={pending}
          >
            {pending ? "Sending…" : "Send request"}
          </button>
        </footer>
      </form>
    </dialog>,
    document.body,
  );
}
