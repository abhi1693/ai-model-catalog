import { Button } from "../../ui/atoms/button";
import { IconButton } from "../../ui/molecules/icon-button";
import { SearchField } from "../../ui/molecules/search-field";
import { ResultCount } from "../../ui/molecules/result-count";
import { useToggle } from "../use-page-options";
import { useHydrated } from "../../ui/atoms/use-hydrated";
import {
  ArrowDown,
  ArrowUp,
  Building2,
  CircleDot,
  SlidersHorizontal,
} from "lucide-react";
import {
  ActiveFilters,
  activeFilters,
  AdvancedFilters,
  MoreFilters,
} from "./advanced";
import { CapabilityIcon } from "./capability-icon";
import { ProviderIcon } from "../providers/provider-icon";
import { Picker } from "../../ui/molecules/picker";
import {
  type BrowseCatalogParams,
  BrowseCatalogSort,
  type BrowseCatalogStatus,
  type BrowsePage,
} from "../../api/catalog";
import { label } from "../format";
type Sort = NonNullable<BrowseCatalogSort>;
type Status = NonNullable<BrowseCatalogStatus>;

export function ModelFilters({
  filters,
  change,
  facets,
  scoped,
  loading,
  count,
}: {
  filters: BrowseCatalogParams;
  change: (value: BrowseCatalogParams) => void;
  facets?: BrowsePage;
  scoped: boolean;
  loading: boolean;
  count?: number;
}) {
  // Server-rendered controls must not accept input until their event handlers are attached.
  const interactive = useHydrated();
  const [expanded, setExpanded] = useToggle("filters", "more");
  const advanced = activeFilters(filters);
  const { q: search = "", sort, descending = false } = filters;
  const provider = filters.provider ?? "";
  const required = filters.capability ?? [];
  const status = filters.status ?? "";
  const features = new Map(
    (facets?.capabilities ?? []).map((name) => [name, label(name)]),
  );
  const icons = new Map(facets?.providers.map((p) => [p.id, p.icon_key]));
  const providers = (facets?.providers ?? []).map(
    ({ id, name }): [string, string] => [id, name],
  );
  const filter = (patch: BrowseCatalogParams) =>
    change({ ...filters, offset: undefined, ...patch });
  const reset = () =>
    change({
      provider: scoped ? provider : undefined,
      sort,
      descending: filters.descending,
    });
  return (
    <>
      <fieldset
        className="controls"
        disabled={!interactive}
        aria-label="Filter models"
      >
        <SearchField
          label={scoped ? "Search models" : "Search models or providers"}
          value={search}
          onChange={(q) => filter({ q: q.slice(0, 512) || undefined })}
        />
        {!scoped && (
          <Picker
            name="Provider"
            icon={Building2}
            search={{ label: "Search providers", empty: "No providers found" }}
            renderIcon={(id) =>
              id ? (
                <ProviderIcon id={id} iconKey={icons.get(id)} />
              ) : (
                <Building2 size={17} />
              )
            }
            value={provider}
            options={[["", "All providers"], ...providers]}
            choose={(v) => filter({ provider: v || undefined })}
          />
        )}
        <Picker
          multiple
          name="Capabilities"
          icon={SlidersHorizontal}
          renderIcon={(name) => <CapabilityIcon name={name} />}
          value={required}
          options={[...features]}
          choose={(v) => filter({ capability: v.length ? v : undefined })}
        />
        <Picker<Status | "">
          name="Status"
          icon={CircleDot}
          value={status}
          options={[
            ["", "All statuses"],
            ...(facets?.statuses ?? []).map((s): [Status, string] => [
              s,
              label(s),
            ]),
          ]}
          choose={(v) => filter({ status: v || undefined })}
        />
        <div className="sort-mobile">
          <Picker<Sort | "">
            name="Sort by"
            value={sort ?? ""}
            options={[
              ["", "Sort by"],
              ...Object.values(BrowseCatalogSort).map((c): [Sort, string] => [
                c,
                c,
              ]),
            ]}
            choose={(column) =>
              filter({ sort: column || undefined, descending: undefined })
            }
          />
          <IconButton
            icon={descending ? ArrowDown : ArrowUp}
            size={15}
            disabled={!sort}
            label={descending ? "Sort ascending" : "Sort descending"}
            onClick={() => filter({ descending: !descending })}
          />
        </div>
      </fieldset>
      <div className="resultline">
        {(loading || count !== undefined) && (
          <ResultCount loading={loading} count={count} noun="model" />
        )}
        <MoreFilters
          expanded={expanded}
          count={advanced}
          toggle={() => setExpanded(!expanded)}
        />
        {!!(
          search ||
          (!scoped && provider) ||
          required.length > 0 ||
          status ||
          advanced
        ) && <Button onClick={reset}>Clear filters</Button>}
        <span>USD per 1M tokens</span>
      </div>
      <div id="advanced" hidden={!expanded}>
        {expanded && (
          <AdvancedFilters
            filters={filters}
            filter={filter}
            facets={facets}
            scoped={scoped}
          />
        )}
      </div>
      <ActiveFilters filters={filters} filter={filter} />
    </>
  );
}
