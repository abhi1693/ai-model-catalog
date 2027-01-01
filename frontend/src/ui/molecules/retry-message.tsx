import type { ReactNode } from "react";
import { Button } from "../atoms/button";

export function RetryMessage({
  children,
  retry,
  inline = false,
  disabled = false,
}: {
  children: ReactNode;
  retry: () => void;
  inline?: boolean;
  disabled?: boolean;
}) {
  return (
    <div role="alert" className={inline ? "inline-error" : "notice"}>
      {children}{" "}
      <Button onClick={retry} disabled={disabled}>
        Retry
      </Button>
    </div>
  );
}
