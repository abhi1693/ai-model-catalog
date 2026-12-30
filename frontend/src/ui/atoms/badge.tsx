import type { ReactNode } from "react";

type Tone = "neutral" | "positive" | "caution" | "negative";

export function Badge({
  tone = "neutral",
  children,
}: {
  tone?: Tone;
  children: ReactNode;
}) {
  return (
    <span className="badge" data-tone={tone}>
      {children}
    </span>
  );
}
