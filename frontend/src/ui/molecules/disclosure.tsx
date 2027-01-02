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
  const initial = useRef({ expanded, onExpandedChange });
  const [state, setState] = useState<"idle" | "open" | "closed">();
  const open = expanded ?? state === "open";
  useEffect(() => {
    const element = ref.current;
    if (!element) return;
    setState(element.open ? "open" : "idle");
    // Adopt a click made before hydration. When it switched panels, only
    // the newly opened member of the group should update the URL.
    const first = initial.current;
    if (first.expanded === undefined || first.expanded === element.open) return;
    if (
      !element.open &&
      Array.from(document.getElementsByName(element.name)).some(
        (peer) => peer instanceof HTMLDetailsElement && peer.open,
      )
    )
      return;
    first.onExpandedChange?.(element.open);
  }, []);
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
        aria-expanded={state && open}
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
        <div>{typeof children === "function" ? children(open) : children}</div>
      )}
    </details>
  );
}
