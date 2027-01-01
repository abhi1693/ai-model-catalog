import React, { useEffect, useRef, useState } from "react";
import { ArrowRight, RotateCcw, X } from "lucide-react";
import { PopupContainer } from "../../../frontend/src/ui/atoms/popup-container";
import RequestFields, { parameters } from "./RequestFields";
import RequestResult from "./RequestResult";
import "./try-controls.css";
import { createPortal } from "react-dom";
import { requestUrl } from "./examples";
import styles from "./TryIt.module.css";

const previewLimit = 64 * 1024;

// Avoid downloading the entire catalog into a dialog.
async function preview(response) {
  if (!response.body) return { text: "" };
  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
  let text = "";
  try {
    while (text.length <= previewLimit) {
      const { done, value } = await reader.read();
      if (done) {
        try {
          return {
            text: JSON.stringify(JSON.parse(text), null, 2),
            format: "json",
          };
        } catch {
          return {
            text,
            format: text.trimStart().startsWith("<") ? "xml" : "text",
          };
        }
      }
      text += value;
    }
    return { text: text.slice(0, previewLimit), truncated: true };
  } finally {
    await reader.cancel();
  }
}

export default function TryIt({ origin, data, onClose }) {
  const dialog = useRef(null);
  const controller = useRef(null);
  const [result, setResult] = useState(null);
  const [pending, setPending] = useState(false);
  const [showResponse, setShowResponse] = useState(false);
  const [revision, setRevision] = useState(0);
  const hasFields = data.parameters.length > 0;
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
    const inputs = parameters(data, new FormData(event.currentTarget));
    const url = requestUrl(origin, data, inputs);
    controller.current = new AbortController();
    setPending(true);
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
      const body = await preview(response);
      const retryAfter =
        response.status === 429 ? response.headers.get("retry-after") : null;
      setResult({
        ...body,
        status: response.status,
        ok: response.ok,
        url,
        retryAfter,
      });
    } catch (error) {
      if (error.name === "AbortError") return;
      setResult({
        error:
          error.name === "TimeoutError"
            ? "The server took longer than 15 seconds. Try again."
            : "Could not reach the API. Check the server address and allowed documentation origin.",
      });
    } finally {
      setPending(false);
    }
    setShowResponse(true);
  }

  return createPortal(
    <dialog
      className={styles.dialog + " api-console"}
      ref={dialog}
      aria-labelledby="try-title"
      onClose={onClose}
      data-result={!!result}
      data-response={showResponse}
      data-fields={hasFields}
    >
      <PopupContainer.Provider value={dialog}>
        <form onSubmit={send}>
          <header className={styles.header}>
            <div>
              <h2 id="try-title">{data.title}</h2>
              <div className={styles.endpoint}>
                <span className="verb operation-GET">GET</span>
                <code>
                  <span>{origin}</span>
                  <wbr />
                  {data.route}
                </code>
              </div>
            </div>
            <button
              className={styles.close}
              aria-label="Close"
              type="button"
              onClick={() => dialog.current.close()}
            >
              <X size={18} aria-hidden />
            </button>
          </header>
          {result && hasFields && (
            <fieldset aria-label="Request view" className={styles.views}>
              <button
                type="button"
                aria-pressed={!showResponse}
                onClick={() => setShowResponse(false)}
              >
                Parameters
              </button>
              <button
                type="button"
                aria-pressed={showResponse}
                onClick={() => setShowResponse(true)}
              >
                Response
              </button>
            </fieldset>
          )}
          <div className={styles.body}>
            {(hasFields || !result) && (
              <RequestFields key={revision} data={data} pending={pending} />
            )}
            {result && <RequestResult result={result} />}
          </div>
          <footer>
            {hasFields && (
              <button
                className={styles.reset}
                type="button"
                disabled={pending}
                onClick={() => {
                  setRevision(revision + 1);
                  setShowResponse(false);
                  setResult(null);
                }}
              >
                <RotateCcw size={15} aria-hidden />
                Reset
              </button>
            )}
            <button className={styles.send} type="submit" disabled={pending}>
              {pending ? "Sending…" : "Send request"}
              <ArrowRight size={16} aria-hidden />
            </button>
          </footer>
        </form>
      </PopupContainer.Provider>
    </dialog>,
    document.body,
  );
}
