import { costFields } from "../pricing/use-workload-options";
import { useQueries } from "@tanstack/react-query";
import { useSearchParams } from "next/navigation";
import { getGetModelQueryOptions, type Offering } from "../../api/catalog";
import { key } from "../format";
import { usePageOptions } from "../use-page-options";

type Selected = { ids: string[]; models?: Offering[] };
function read(params: URLSearchParams): Selected {
  const ids = [...new Set(params.getAll("compare"))]
    .filter((id) => /^[a-zA-Z0-9._-]+\/.+/.test(id))
    .slice(0, 5);
  return { ids };
}
export function useComparison(visible: Offering[]) {
  const params = useSearchParams();
  const [current, change] = usePageOptions<Selected>(
    params ? read(params) : { ids: [] },
    read,
    (next) => {
      const query = new URLSearchParams();
      for (const id of next.ids) query.append("compare", id);
      return "?" + query;
    },
    ["compare"],
  );
  // Keep selections across searches. After a reload, look up only the IDs
  // that are absent from the server-rendered results.
  const known = new Map(
    [...(current.models ?? []), ...visible].map((m) => [key(m), m]),
  );
  const missing = current.ids.filter((id) => !known.has(id));
  const restored = useQueries({
    queries: missing.map((id) => {
      const slash = id.indexOf("/");
      return getGetModelQueryOptions(
        { provider: id.slice(0, slash), upstream_id: id.slice(slash + 1) },
        { query: { retry: false, staleTime: 60000 } },
      );
    }),
  });
  for (const result of restored) {
    const model = result.data?.models[0];
    if (model) known.set(key(model), model);
  }
  const selection = current.ids.flatMap((id) => known.get(id) ?? []);
  function setSelection(models: Offering[]) {
    change({ ids: models.map((model) => key(model)), models }, false, [
      "dialog",
      "estimate",
      ...costFields,
    ]);
  }
  return {
    selection,
    setSelection,
    loading: restored.some((result) => result.isPending),
    failed: restored.some((result) => result.isError),
  };
}
