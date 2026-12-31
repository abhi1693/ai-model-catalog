"use client";

import { createContext, type RefObject } from "react";

// A modal makes everything outside its own subtree inert, including body portals.
export const PopupContainer = createContext<
  RefObject<HTMLElement | null> | undefined
>(undefined);
