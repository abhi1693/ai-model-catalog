"use client";

import { type ReactNode, useEffect, useRef, useState } from "react";

export function Disclosure({
  group,
  title,
  defer = false,
  expanded,
  onExpandedChange,
  children,
}: {
  group: string;
  title: ReactNode;
  defer?: boolean;
  expanded?: boolean;
  onExpandedChange?: (open: boolean) => void;
  children: ReactNode | ((open: boolean) => ReactNode);
}) {
  const ref = useRef<HTMLDetailsElement>(null);
  const [state, setState] = useState<"idle" | "open" | "closed">();
  const open = state && state === "open";
  useEffect(() => setState(ref.current?.open ? "open" : "idle"), []);
  // An early click legitimately changes the native open attribute before
  // hydration. Read it on mount and keep checking the summary and contents.
  return (
    <details
      suppressHydrationWarning
      name={group}
      ref={ref}
      open={expanded}
      onToggle={(event) => {
        const next = event.currentTarget.open;
        setState(next ? "open" : "closed");
        if (next !== expanded) onExpandedChange?.(next);
      }}
    >
      <summary
        role="button"
        aria-expanded={open}
        onClick={
          onExpandedChange
            ? (event) => {
                event.preventDefault();
                onExpandedChange(!expanded);
              }
            : undefined
        }
      >
        {title}
      </summary>
      {/* Serve the fallback without scripts, then mount the editor at first use.
          Keep it mounted on later closes to preserve entered values. */}
      {(!defer || state !== "idle") && (
        <div>
          {typeof children === "function" ? children(!!open) : children}
        </div>
      )}
    </details>
  );
}
