"use client";

import { useRef, useState, useSyncExternalStore } from "react";
import { useSearchParams } from "next/navigation";

type Params = Pick<URLSearchParams, "get" | "getAll">;

function subscribe(changed: () => void) {
  window.addEventListener("popstate", changed);
  return () => window.removeEventListener("popstate", changed);
}

function owned(params: URLSearchParams, fields: readonly string[]) {
  const result = new URLSearchParams();
  for (const field of fields) {
    for (const value of params.getAll(field)) result.append(field, value);
  }
  return result.toString();
}

// Every control owns a small set of keys. Editing one must not erase a
// comparison, another panel, unrelated query parameters or the anchor.
export function usePageOptions<T>(
  initial: T,
  read: (params: URLSearchParams) => T,
  url: (value: T) => string,
  fields: readonly string[],
) {
  const params = useSearchParams();
  const editing = useRef({ href: "", at: 0 });
  const encode = (value: T) => new URLSearchParams(url(value).split("?")[1]);
  const [draft, setDraft] = useState(() => ({
    value: initial,
    key: owned(encode(initial), fields),
  }));
  // Next may restore a previous server tree after a second popstate.
  // Subscribe to the browser entry itself, including while that tree mounts.
  const key = useSyncExternalStore(
    subscribe,
    () =>
      params
        ? owned(new URLSearchParams(window.location.search), fields)
        : draft.key,
    () => draft.key,
  );
  // Keep the exact draft (e.g. trailing spaces) until its own fields change.
  const value =
    key === draft.key ? draft.value : read(new URLSearchParams(key));
  if (key !== draft.key) setDraft({ key, value });

  function change(next: T, typing = false, clear: readonly string[] = []) {
    const location = window.location;
    const query = new URLSearchParams(location.search);
    for (const field of fields) query.delete(field);
    encode(next).forEach((value, name) => query.append(name, value));
    clear.forEach((name) => query.delete(name));
    setDraft({ value: next, key: owned(query, fields) });
    const search = query.size ? "?" + query.toString() : "";
    if (search === location.search) return;
    const now = Date.now();
    const replace =
      typing &&
      editing.current.href === location.href &&
      now - editing.current.at < 1000;
    const href = location.pathname + search + location.hash;
    if (replace) window.history.replaceState(null, "", href);
    else window.history.pushState(null, "", href);
    editing.current = { href: location.href, at: typing ? now : 0 };
  }
  return [value, change] as const;
}

export function useOption(name: string) {
  const params = useSearchParams();
  function read(input: Params) {
    return input.get(name) ?? "";
  }
  const [value, change] = usePageOptions(
    params ? read(params) : "",
    read,
    (next) => (next ? "?" + new URLSearchParams({ [name]: next }) : "?"),
    [name],
  );
  return [
    value,
    (next: string, clear?: readonly string[]) => change(next, false, clear),
  ] as const;
}

export function useToggle(name: string, value = "true") {
  const [option, change] = useOption(name);
  return [
    option === value,
    (on: boolean, clear?: readonly string[]) => change(on ? value : "", clear),
  ] as const;
}

export function useExpanded(name: string, id: number) {
  const params = useSearchParams();
  const read = (input: Params) => input.getAll(name);
  const [ids, change] = usePageOptions(
    params ? read(params) : [],
    read,
    (values) => {
      const query = new URLSearchParams();
      for (const value of values) query.append(name, value);
      return "?" + query;
    },
    [name],
  );
  const value = String(id);
  const open = ids.includes(value);
  return [
    open,
    () => change(open ? ids.filter((item) => item !== value) : [...ids, value]),
  ] as const;
}
