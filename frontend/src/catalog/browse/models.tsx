import { useOption } from "../use-page-options";
import { useComparison } from "../comparison/use-comparison";
import type { BrowseCatalogParams, BrowsePage } from "../../api/catalog";
import { Comparison } from "../comparison/comparison";
import dynamic from "next/dynamic";
import { ModelFilters } from "./model-filters";
import { ModelTable } from "./model-table";
import { key } from "../format";

const ModelDialog = dynamic(
  () => import("../details/model-dialog").then((module) => module.ModelDialog),
  { ssr: false },
);

export function Models({
  scoped,
  loading,
  catalog,
  facets,
  filters,
  change,
}: {
  scoped: boolean;
  loading: boolean;
  catalog?: BrowsePage;
  facets?: BrowsePage;
  filters: BrowseCatalogParams;
  change: (value: BrowseCatalogParams) => void;
}) {
  const [selected, setSelected] = useOption("model");
  const models = catalog?.models ?? [];
  const {
    selection,
    setSelection,
    loading: restoring,
    failed,
  } = useComparison(models);
  const count = catalog?.total ?? 0;
  const showSkeleton = loading && !catalog;
  const related = selected ? [...models, ...(catalog?.related ?? [])] : [];
  const model = selected ? related.find((m) => key(m) === selected) : undefined;

  return (
    <>
      <ModelFilters
        count={catalog?.total}
        loading={loading}
        facets={facets}
        filters={filters}
        change={change}
        scoped={scoped}
      />
      {(catalog || loading) && (
        <ModelTable
          models={models}
          count={count}
          loading={showSkeleton}
          filters={filters}
          change={change}
          scoped={scoped}
          selection={selection}
          setSelection={setSelection}
          select={setSelected}
        />
      )}
      {failed && (
        <p role="alert" className="warning">
          Could not restore all selected models.{" "}
          <button type="button" onClick={() => setSelection(selection)}>
            Remove unavailable models
          </button>
        </p>
      )}
      {!restoring && (
        <Comparison selection={selection} setSelection={setSelection} />
      )}
      {model && catalog && (
        <ModelDialog
          model={model}
          sources={catalog.sources}
          models={related}
          choose={setSelected}
          close={() => setSelected("")}
        />
      )}
    </>
  );
}
