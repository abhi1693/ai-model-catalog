"use client";
import { Button } from "../atoms/button";
import { Check, Copy } from "lucide-react";
import { useEffect, useId, useRef, useState } from "react";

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

export function CopyField({
  value,
  subject,
}: {
  value: string;
  subject: string;
}) {
  const hint = useId();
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
    <Button
      className="copy-field"
      aria-label={"Copy " + subject + " " + value}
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
        {message || "Click to copy " + subject}
      </span>
    </Button>
  );
}
