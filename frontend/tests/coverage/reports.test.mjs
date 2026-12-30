import assert from "node:assert/strict";
import { readFileSync, existsSync } from "node:fs";
import test from "node:test";

// A report with hashed bundle paths will upload successfully but cannot be
// associated with source files by SonarCloud.
for (const [target, example] of [
  ["browser", "frontend/src/ui/molecules/search-field.tsx"],
  ["server", "frontend/src/app/llms.txt/route.ts"],
]) {
  test(target + " coverage maps executed lines to repository sources", () => {
    const lcov = readFileSync("reports/" + target + ".info", "utf8");
    const records = lcov.split("end_of_record").filter((r) => r.trim());
    const sources = records.map((record) => {
      const name = record.match(/^SF:(.+)$/m)?.[1];
      assert.ok(name?.startsWith("frontend/src/"), name);
      assert.ok(existsSync("../" + name), name);
      assert.notEqual(name, "frontend/src/api/catalog.ts");
      if (name === example) assert.match(record, /^DA:\d+,[1-9]/m);
      return name;
    });
    assert.ok(sources.includes(example), "missing " + example);
    if (target === "server") {
      const discovery = records.find((r) =>
        r.includes("SF:frontend/src/catalog/discovery.ts\n"),
      );
      assert.ok(discovery, "missing agent discovery coverage");
      assert.match(discovery, /^DA:\d+,[1-9]/m);
    }
  });
}
