import { after } from "node:test";
import { JSDOM } from "jsdom";

// Install the DOM before React initializes its event handlers.
const { window } = new JSDOM(
  "<!doctype html><html lang='en'><body></body></html>",
  {
    url: "https://example.org/changes",
  },
);
Object.assign(globalThis, {
  window,
  document: window.document,
  Node: window.Node,
  Element: window.Element,
  HTMLElement: window.HTMLElement,
  getComputedStyle: window.getComputedStyle,
});
after(() => window.close());
