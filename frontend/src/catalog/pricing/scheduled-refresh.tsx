"use client";

import { useRouter } from "next/navigation";
import { useEffect } from "react";

export function ScheduledRefresh({ until }: { until: string }) {
  const router = useRouter();
  useEffect(() => {
    // Refresh the server-rendered model, preserving the open calculator and its inputs.
    const timer = window.setTimeout(
      () => router.refresh(),
      Date.parse(until) - Date.now(),
    );
    return () => window.clearTimeout(timer);
  }, [router, until]);
  return null;
}
