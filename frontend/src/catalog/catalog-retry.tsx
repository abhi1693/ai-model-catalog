import { type ComponentProps, useEffect, useState } from "react";
import { type ApiError, rateLimit } from "../api/request";
import { rateLimitMessage } from "./format";
import { RetryMessage } from "../ui/molecules/retry-message";

export function CatalogRetry({
  error,
  children,
  ...props
}: ComponentProps<typeof RetryMessage> & { error: unknown }) {
  const [elapsed, setElapsed] = useState<ApiError>();
  const limited = rateLimit(error);
  useEffect(() => {
    if (!limited?.retryAfter) return;
    const timer = window.setTimeout(
      () => setElapsed(limited),
      limited.retryAfter * 1000,
    );
    return () => window.clearTimeout(timer);
  }, [limited]);
  const wait = limited === elapsed ? undefined : limited?.retryAfter;
  return (
    <RetryMessage {...props} disabled={!!wait}>
      {limited ? rateLimitMessage(wait) : children}
    </RetryMessage>
  );
}
