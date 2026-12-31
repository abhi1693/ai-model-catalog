"use client";

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { refreshInterval } from "../catalog/pricing/expiry";
import { registerCatalogTools } from "../catalog/webmcp";
import { type ReactNode, useEffect, useState } from "react";

export function Queries({ children }: { children: ReactNode }) {
  useEffect(registerCatalogTools, []);
  const [client] = useState(
    () =>
      new QueryClient({
        defaultOptions: {
          queries: {
            staleTime: 60_000,
            refetchInterval: refreshInterval,
            retry: 1,
          },
        },
      }),
  );
  return <QueryClientProvider client={client}>{children}</QueryClientProvider>;
}
