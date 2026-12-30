import { useState } from "react";
import type {
  Offering,
  BrowseCatalogParams,
  BrowsePage,
} from "../../api/catalog";
import { Comparison } from "../comparison/comparison";
import { ModelDialog } from "../details/model-dialog";
import { ModelFilters } from "./model-filters";
import { ModelTable } from "./model-table";
import { key } from "../format";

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
  const [selection, setSelection] = useState<Offering[]>([]);
  const [selected, setSelected] = useState<string>();
  const models = catalog?.models ?? [];
  const count = catalog?.total ?? 0;
  const showSkeleton = loading && !catalog;
  const related = selected ? [...models, ...(catalog?.related ?? [])] : [];
  const model = selected ? related.find((m) => key(m) === selected) : undefined;

  return (
    <>
      <ModelFilters
        count={showSkeleton ? undefined : count}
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
      <Comparison selection={selection} setSelection={setSelection} />
      {model && catalog && (
        <ModelDialog
          model={model}
          sources={catalog.sources}
          models={related}
          choose={setSelected}
          close={() => setSelected(undefined)}
        />
      )}
    </>
  );
}
