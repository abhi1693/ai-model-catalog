import type { ComponentProps } from "react";
import type { BrowseCatalogParams, Offering } from "../../api/catalog";
import { Pagination } from "../../ui/molecules/pagination";
import { ResultsTable } from "../../ui/organisms/results-table";
import type { SelectionProps } from "../comparison/comparison";
import { key } from "../format";
import { ModelRow } from "./model-row";
import { ModelRowSkeleton } from "./model-row-skeleton";
const columns = [
  "Model",
  "Provider",
  "Input",
  "Output",
  "Context",
  "Capabilities",
  "Status",
] as const;
const size = 20;

type Props = SelectionProps & {
  filters: BrowseCatalogParams;
  change: (value: BrowseCatalogParams) => void;
  scoped: boolean;
  count: number;
  models: Offering[];
  loading: boolean;
  select: (id: string) => void;
};
export function ModelTable({
  filters,
  change,
  models,
  count,
  scoped,
  loading,
  select,
  ...selection
}: Props) {
  const { offset = 0, sort, descending = false } = filters;
  const headings: ComponentProps<typeof ResultsTable>["columns"] = columns.map(
    (column) => {
      if (scoped && column === "Provider") return { label: "Type" };
      if (column === "Capabilities") return { label: column };
      const sorted = sort === column;
      return {
        label: column,
        direction: sorted
          ? descending
            ? "descending"
            : "ascending"
          : undefined,
        onSort: () =>
          change({
            ...filters,
            offset: undefined,
            sort: column,
            descending: (sorted && !descending) || undefined,
          }),
      };
    },
  );
  if (!loading && !models.length)
    return <div className="notice">No matching models</div>;
  return (
    <ResultsTable
      label="Model offerings"
      loading={loading}
      columns={headings}
      actionLabel="Compare"
      footer={
        !loading && (
          <Pagination
            offset={offset}
            count={models.length}
            total={count}
            pageSize={size}
            onChange={(next) =>
              change({ ...filters, offset: next || undefined })
            }
          />
        )
      }
    >
      {loading
        ? Array.from({ length: size }, (_, i) => (
            <ModelRowSkeleton key={i} columns={columns} />
          ))
        : models.map((m) => (
            <ModelRow
              key={key(m)}
              model={m}
              select={select}
              scoped={scoped}
              {...selection}
            />
          ))}
    </ResultsTable>
  );
}
