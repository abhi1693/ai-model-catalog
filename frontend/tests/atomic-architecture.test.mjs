import assert from "node:assert/strict";
import { readdirSync, readFileSync } from "node:fs";
import { dirname, join, relative, resolve, sep } from "node:path";
import { fileURLToPath } from "node:url";
import test from "node:test";

const src = resolve(dirname(fileURLToPath(import.meta.url)), "../src");
const ui = join(src, "ui");
const layers = ["atoms", "molecules", "organisms", "templates"];

function modules(folder) {
  return readdirSync(folder, { withFileTypes: true }).flatMap((entry) => {
    const path = join(folder, entry.name);
    if (entry.isDirectory()) return modules(path);
    return /\.[cm]?[jt]sx?$/.test(entry.name) ? [path] : [];
  });
}

function imports(file) {
  const source = readFileSync(file, "utf8");
  return Array.from(
    source.matchAll(
      /\b(?:from\s*|(?:import|require)\s*\(?\s*)["']([^"']+)["']/g,
    ),
    ([, path]) =>
      path.startsWith("@/")
        ? join(src, path.slice(2))
        : path.startsWith(".")
          ? resolve(dirname(file), path)
          : path,
  );
}

await test("the application composes all four shared UI layers", () => {
  const files = modules(src);
  const tree = new Map(
    files.map((file) => [file.replace(/\.[cm]?[jt]sx?$/, ""), file]),
  );
  const visited = new Set();
  function visit(file) {
    if (!file || visited.has(file)) return;
    visited.add(file);
    for (const dependency of imports(file)) visit(tree.get(dependency));
  }
  files
    .filter(
      (file) =>
        file.startsWith(join(src, "app") + sep) && file.endsWith(".tsx"),
    )
    .forEach(visit);
  for (const layer of layers) {
    const components = [...visited].filter(
      (file) => file.startsWith(join(ui, layer) + sep) && file.endsWith(".tsx"),
    );
    assert.ok(components.length, "No rendered components from ui/" + layer);
  }
});

await test("shared controls depend only on their own or lower layers and have no data clients", () => {
  const violations = [];
  for (const file of modules(ui)) {
    const [layer] = relative(ui, file).split(sep);
    const level = layers.indexOf(layer);
    if (level < 0)
      violations.push(
        relative(src, file) + " is outside the layer directories",
      );
    for (const dependency of imports(file)) {
      const local = dependency.startsWith(src + sep);
      const [target] = relative(ui, dependency).split(sep);
      if (
        (local &&
          (layers.indexOf(target) < 0 || layers.indexOf(target) > level)) ||
        dependency.startsWith("@tanstack/react-query") ||
        dependency.startsWith("next/headers")
      ) {
        violations.push(
          relative(src, file) +
            " imports " +
            (local ? relative(src, dependency) : dependency),
        );
      }
    }
  }
  assert.deepEqual(violations, []);
});
