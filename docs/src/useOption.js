import { useEffect, useRef } from "react";
import { useHistory, useLocation } from "@docusaurus/router";
import useIsBrowser from "@docusaurus/useIsBrowser";

function useQuery() {
  const history = useHistory();
  const location = useLocation();
  const browser = useIsBrowser();
  const query = new URLSearchParams(browser ? location.search : "");
  // Docusaurus focuses the skip link on every push. Keep keyboard focus
  // in place for a choice that changes only the current page's query.
  const active = useRef(null);
  useEffect(() => {
    if (document.activeElement === document.body)
      active.current?.focus({ preventScroll: true });
    active.current = null;
  }, [location]);
  function push() {
    active.current = document.activeElement;
    history.push({
      pathname: location.pathname,
      hash: location.hash,
      search: query.toString(),
    });
  }
  return { query, push, history, location, browser };
}

export default function useOption(name, options, fallback) {
  const { query, push, history, location, browser } = useQuery();
  // The language preference can change after this history entry was
  // created. Keep the original selection available for Back after reload.
  const remembered =
    browser && name === "language" && location.state?.requestLanguage;
  const current = query.get(name) ?? remembered;
  const value = options.includes(current) ? current : fallback;
  function change(next) {
    if (next === value) return;
    if (name === "language" && !query.has(name)) {
      history.replace({
        ...location,
        state: { ...location.state, requestLanguage: value },
      });
    }
    if (next) query.set(name, next);
    else query.delete(name);
    push();
  }
  return [value, change];
}

export function useDialogOption(name, value) {
  const [open, change] = useOption(name, [value], "");
  const trigger = useRef(null);
  const wasOpen = useRef(false);
  useEffect(() => {
    if (wasOpen.current && !open)
      trigger.current?.focus({ preventScroll: true });
    wasOpen.current = !!open;
  }, [open]);
  return { open, trigger, show: () => change(value), close: () => change("") };
}

export function useExpansion(field) {
  const { query, push } = useQuery();
  const open = query.getAll("field").includes(field);
  function toggle(event) {
    event.preventDefault();
    if (open) query.delete("field", field);
    else query.append("field", field);
    push();
  }
  return { open, toggle };
}
