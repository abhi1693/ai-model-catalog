"use client";

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { registerCatalogTools } from "../catalog/webmcp";
import { useEffect, useState, type ReactNode } from "react";

export function Queries({ children }: { children: ReactNode }) {
  useEffect(registerCatalogTools, []);
  const [client] = useState(
    () =>
      new QueryClient({
        defaultOptions: {
          queries: {
            staleTime: 60_000,
            refetchInterval: 30 * 60_000,
            retry: 1,
          },
        },
      }),
  );
  return <QueryClientProvider client={client}>{children}</QueryClientProvider>;
}
