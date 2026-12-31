// Convert browser, server and unit test V8 ranges to the same repository-relative
// TypeScript paths used by the scanner, including Turbopack's indexed maps.
import { mergeScriptCovs } from "@bcoe/v8-coverage";
import { AnyMap, encodedMap } from "@jridgewell/trace-mapping";
import { CoverageReport } from "monocart-coverage-reports";
import { copyFileSync, existsSync, readdirSync, readFileSync } from "node:fs";
import { basename, dirname, join, resolve, sep } from "node:path";
import { fileURLToPath } from "node:url";

const root = process.cwd();
const browser = resolve(".next/static/chunks");

function loadChunks(target) {
  const directory = ".next/coverage/" + target;
  const bundleRoot = resolve(".next", target) + sep;
  const entries = new Map();
  for (const name of readdirSync(directory)) {
    if (!name.endsWith(".json")) continue;
    const { result } = JSON.parse(readFileSync(join(directory, name), "utf8"));
    for (const entry of result) {
      // Resolve only files from this build. Never fetch a map URL from a page.
      let file;
      if (target !== "browser") {
        if (!entry.url.startsWith("file:")) continue;
        file = fileURLToPath(entry.url);
        if (!file.startsWith(bundleRoot)) continue;
      } else {
        file = join(browser, basename(new URL(entry.url).pathname));
      }
      if (!file.endsWith(".js") || !existsSync(file)) continue;
      if (!entries.has(file)) entries.set(file, []);
      entries.get(file).push(entry);
    }
  }
  return entries;
}

function sourcePath(file) {
  if (file.includes("node_modules")) return file;
  if (file.endsWith("/next.config.ts")) return "next.config.ts";
  return decodeURIComponent(file).replace(/^.*?\/src\//, "src/");
}

function isSource(file) {
  return (
    (file.startsWith("src/") || file === "next.config.ts") &&
    /\.tsx?$/.test(file) &&
    file !== "src/api/catalog.ts" &&
    existsSync(file)
  );
}

function hasImplementation(file) {
  if (!isSource(file)) return false;
  if (!file.endsWith("/route.ts")) return true;
  // V8 counts the bundle's export binding as a line even when the only
  // source is a GET re-export. Measure the actual handler in its own module.
  const source = readFileSync(file, "utf8").trim();
  return !/^export \{ \w+ as GET \} from "[^"\n]+";$/.test(source);
}

async function generate(target) {
  const chunks = [];
  for (const [file, entries] of loadChunks(target)) {
    const source = readFileSync(file, "utf8");
    const match = /sourceMappingURL=([\w.-]+\.js\.map)\s*$/.exec(source);
    const map = match ? join(dirname(file), match[1]) : file + ".map";
    if (!existsSync(map)) continue;
    const sourceMap = encodedMap(AnyMap(JSON.parse(readFileSync(map, "utf8"))));
    if (!sourceMap.sources.some((path) => isSource(sourcePath(path)))) continue;
    chunks.push({ ...mergeScriptCovs(entries), source, sourceMap });
  }
  if (!chunks.length) throw new Error("Missing " + target + " source coverage");
  const outputDir = resolve(".next/coverage", target + "-report");
  const report = new CoverageReport({
    outputDir,
    reports: [["lcovonly", { projectRoot: dirname(root) }], "console-summary"],
    sourcePath,
    sourceFilter: hasImplementation,
  });
  await report.add(chunks);
  await report.generate();
  copyFileSync(join(outputDir, "lcov.info"), "reports/" + target + ".info");
}

await generate("browser");
await generate("server");
await generate("unit");
