"use client";

import { type ReactNode, useEffect, useRef, useState } from "react";

export function Disclosure({
  group,
  title,
  defer = false,
  children,
}: {
  group: string;
  title: ReactNode;
  defer?: boolean;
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
      onToggle={(event) =>
        setState(event.currentTarget.open ? "open" : "closed")
      }
    >
      <summary role="button" aria-expanded={open}>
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
