import type { ReactNode } from "react";
import { Button } from "../atoms/button";

export function RetryMessage({
  children,
  retry,
  inline = false,
}: {
  children: ReactNode;
  retry: () => void;
  inline?: boolean;
}) {
  return (
    <div role="alert" className={inline ? "inline-error" : "notice"}>
      {children} <Button onClick={retry}>Retry</Button>
    </div>
  );
}
