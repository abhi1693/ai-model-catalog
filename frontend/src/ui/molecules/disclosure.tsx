"use client";

import { type ReactNode, useEffect, useRef, useState } from "react";

export function Disclosure({
  group,
  title,
  children,
}: {
  group: string;
  title: ReactNode;
  children: ReactNode | ((open: boolean) => ReactNode);
}) {
  const ref = useRef<HTMLDetailsElement>(null);
  const [open, setOpen] = useState<boolean>();
  useEffect(() => setOpen(ref.current?.open), []);
  // An early click legitimately changes the native open attribute before
  // hydration. Read it on mount and keep checking the summary and contents.
  return (
    <details
      suppressHydrationWarning
      name={group}
      ref={ref}
      onToggle={(event) => setOpen(event.currentTarget.open)}
    >
      <summary role="button" aria-expanded={open}>
        {title}
      </summary>
      <div>{typeof children === "function" ? children(!!open) : children}</div>
    </details>
  );
}
