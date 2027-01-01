import { useSearchParams } from "next/navigation";
import type { Offering } from "../../api/catalog";
import { usePageOptions } from "../use-page-options";
import {
  choices,
  flags,
  switches,
  type Usage,
  type usageFields,
} from "./usage";

const toggles = [...switches, ...flags, "explicit_cache"] as const;
const pickers = [...choices, "cache_ttl"] as const;
const prefix = "cost.";
const routeKey = (index: number) => prefix + "route" + (index ? index + 1 : "");
export const costFields = [
  ...[...pickers, ...toggles].map((field) => prefix + field),
  ...Array.from({ length: 5 }, (_, index) => routeKey(index)),
  "usage",
];

type Options = {
  values: Usage;
  routes: string[];
  expanded?: boolean;
};

function encode({ values, routes, expanded }: Options) {
  const query = new URLSearchParams();
  for (const field of [...pickers, ...toggles]) {
    if (values[field] != null) query.set(prefix + field, String(values[field]));
  }
  routes.forEach((value, index) => {
    if (value) query.set(routeKey(index), value);
  });
  if (expanded) query.set("usage", "more");
  return "?" + query;
}

// Only choices from the current offering can enter the URL. Quantities,
// account usage and execution times stay in the current form.
export function useWorkloadOptions(
  models: Offering[],
  fields: ReturnType<typeof usageFields>,
) {
  const params = useSearchParams();
  function read(query: URLSearchParams): Options {
    const values: Usage = {};
    for (const field of choices) {
      const choice = query.get(prefix + field);
      if (choice && fields.dimensions.get(field)?.has(choice))
        values[field] = choice;
    }
    const duration = query.get(prefix + "cache_ttl");
    if (duration && fields.durations.includes(duration))
      values.cache_ttl = duration;
    for (const field of toggles) {
      if (
        field === "explicit_cache"
          ? !fields.explicit
          : !fields.dimensions.has(field)
      )
        continue;
      const value = query.get(prefix + field);
      if (value === "true" || value === "false")
        values[field] = value === "true";
    }
    const routes = models.map(
      (m, i) =>
        m.routes?.find((r) => r.id === query.get(routeKey(i)))?.id ?? "",
    );
    return {
      values,
      routes,
      expanded: query.get("usage") === "more" || undefined,
    };
  }
  return usePageOptions(
    params ? read(params) : { values: {}, routes: [] },
    read,
    encode,
    costFields,
  );
}
