import React, { memo, useEffect, useRef, useState } from "react";
import { ArrowUpRight, Check, Copy } from "lucide-react";
import { Highlight } from "prism-react-renderer";
import styles from "./TryIt.module.css";

const Body = memo(function Body({ result }) {
  const { format, text } = result;
  if (!text) return "No response body.";
  // Bound the number of highlighted elements even for very dense exports.
  if (text.length > 32768 || !["json", "xml"].includes(format)) return text;
  return (
    <Highlight language={format} code={text} theme={{ plain: {}, styles: [] }}>
      {({ tokens }) =>
        tokens.map((line, i) => (
          <React.Fragment key={i}>
            {i > 0 && "\n"}
            {line.map((token, j) => (
              <span key={j} className={"token " + token.types.join(" ")}>
                {token.content}
              </span>
            ))}
          </React.Fragment>
        ))
      }
    </Highlight>
  );
});

function selectAndCopy(element) {
  const selection = window.getSelection();
  if (!selection) return false;
  selection.selectAllChildren(element);
  try {
    return document.execCommand("copy");
  } finally {
    selection.removeAllRanges();
  }
}

export default function RequestResult({ result }) {
  const body = useRef(null);
  const [notice, setNotice] = useState(null);
  const message = notice?.result === result ? notice.message : "";
  useEffect(() => {
    if (body.current) body.current.scrollTop = 0;
  }, [result]);
  useEffect(() => {
    if (!notice) return;
    const timer = setTimeout(() => setNotice(null), 1800);
    return () => clearTimeout(timer);
  }, [notice]);

  async function copy() {
    try {
      if (navigator.clipboard?.writeText)
        await navigator.clipboard.writeText(result.text);
      else if (!selectAndCopy(body.current)) throw new Error();
      setNotice({ result, message: "Copied" });
    } catch {
      setNotice({ result, message: "Copy failed" });
    }
  }

  return (
    <section className={styles.response} aria-label="Response">
      <div className={styles.heading}>
        <h3>Response</h3>
        <output className={result.ok ? styles.ok : styles.failed}>
          {result.status ? "HTTP " + result.status : "Request failed"}
        </output>
      </div>
      {result.error ? (
        <p role="alert">{result.error}</p>
      ) : (
        <>
          {result.retryAfter && (
            <p>
              Retry-After: {result.retryAfter}{" "}
              {result.retryAfter === "1" ? "second" : "seconds"}
            </p>
          )}
          {result.truncated && (
            <p>Preview truncated. Open the response for the complete file.</p>
          )}
          <div className={styles.viewer}>
            <div className={styles.actions}>
              <span>{result.format?.toUpperCase() ?? "Preview"}</span>
              {result.text && (
                <button
                  type="button"
                  onClick={copy}
                  aria-label={
                    result.truncated ? "Copy preview" : "Copy response"
                  }
                >
                  {message === "Copied" ? (
                    <Check size={15} aria-hidden />
                  ) : (
                    <Copy size={15} aria-hidden />
                  )}
                  <span aria-live="polite">{message || "Copy"}</span>
                </button>
              )}
              <a
                href={result.url}
                target="_blank"
                rel="noreferrer"
                aria-label="Open response"
              >
                Open
                <ArrowUpRight size={16} aria-hidden />
              </a>
            </div>
            <pre ref={body}>
              <code>
                <Body result={result} />
              </code>
            </pre>
          </div>
        </>
      )}
    </section>
  );
}
