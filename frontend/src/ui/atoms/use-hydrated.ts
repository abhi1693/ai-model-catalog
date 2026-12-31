"use client";

import { useSyncExternalStore } from "react";

// The initial client render must match the server, including native form controls.
const subscribe = () => () => {};

export function useHydrated() {
  return useSyncExternalStore(
    subscribe,
    () => true,
    () => false,
  );
}
