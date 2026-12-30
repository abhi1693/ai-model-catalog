"use client";
import { Check, Copy } from "lucide-react";
import { useEffect, useId, useRef, useState } from "react";
import type { Offering } from "../api/catalog";

// Plain HTTP LAN previews may have no async Clipboard API.
function copySelection(element: HTMLElement) {
  const selection = window.getSelection();
  if (!selection) return false;
  selection.selectAllChildren(element);
  try {
    return document.execCommand("copy");
  } finally {
    selection.removeAllRanges();
  }
}

export function CopyId({
  value,
  canonical = false,
  subject,
}: {
  value: Offering["upstream_id"];
  canonical?: boolean;
  subject?: string;
}) {
  const hint = useId();
  const label = subject ?? (canonical ? "canonical ID" : "model ID");
  const text = useRef<HTMLElement>(null);
  const [message, setMessage] = useState("");
  useEffect(() => {
    if (!message) return;
    const timeout = window.setTimeout(() => setMessage(""), 1800);
    return () => window.clearTimeout(timeout);
  }, [message]);
  async function copy() {
    try {
      if (navigator.clipboard?.writeText)
        await navigator.clipboard.writeText(value);
      else if (!text.current || !copySelection(text.current)) throw new Error();
      setMessage("Copied");
    } catch {
      setMessage("Could not copy");
    }
  }
  return (
    <button
      type="button"
      className="copy-id"
      aria-label={"Copy " + label}
      aria-describedby={hint}
      onClick={copy}
    >
      <code ref={text}>{value}</code>
      {message === "Copied" ? <Check size={13} /> : <Copy size={13} />}
      <span
        role="tooltip"
        aria-live="polite"
        id={hint}
        className={message ? "feedback" : ""}
      >
        {message || "Click to copy " + label}
      </span>
    </button>
  );
}
