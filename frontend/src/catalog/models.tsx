import { RateCell } from "./rate-cell";
import { Comparison, CompareButton } from "./compare";
import {
  MoreFilters,
  AdvancedFilters,
  ActiveFilters,
  activeFilters,
} from "./advanced";
import { ProviderIcon } from "./provider-icon";
import { Picker } from "./picker";
import {
  ArrowDown,
  ArrowUp,
  ArrowUpDown,
  ChevronLeft,
  ChevronRight,
  Search,
  SlidersHorizontal,
  Building2,
  CircleDot,
} from "lucide-react";
import { useState, useEffect } from "react";
import {
  BrowseCatalogSort,
  type BrowsePage,
  type BrowseCatalogParams,
  type BrowseCatalogStatus,
  type Offering,
} from "../api/catalog";
import { capabilities, key, label, tokens, modelPath } from "./format";
import { Details } from "./details";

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
type Sort = NonNullable<BrowseCatalogSort>;
type Status = NonNullable<BrowseCatalogStatus>;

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
  // Server-rendered controls must not accept input until their event handlers are attached.
  const [interactive, setInteractive] = useState(false);
  useEffect(() => setInteractive(true), []);
  const [selection, setSelection] = useState<Offering[]>([]);
  const [expanded, setExpanded] = useState(false);
  const advanced = activeFilters(filters);
  const [selected, setSelected] = useState<string>();
  const { q: search = "", offset = 0, sort, descending = false } = filters;
  const provider = filters.provider ?? "";
  const required = filters.capability ?? [];
  const status = filters.status ?? "";
  const features = new Map(
    (facets?.capabilities ?? []).map((name) => [name, label(name)]),
  );
  const providers = (facets?.providers ?? []).map(
    ({ id, name }): [string, string] => [id, name],
  );
  const models = catalog?.models ?? [];
  const count = catalog?.total ?? 0;
  const showSkeleton = loading && !catalog;
  const related = selected ? [...models, ...(catalog?.related ?? [])] : [];
  const model = selected ? related.find((m) => key(m) === selected) : undefined;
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
        <label className="search">
          <Search size={18} />
          <input
            type="search"
            placeholder={
              scoped ? "Search models…" : "Search models or providers…"
            }
            aria-label={scoped ? "Search models" : "Search models or providers"}
            value={search}
            onChange={(e) => filter({ q: e.target.value || undefined })}
          />
        </label>
        {!scoped && (
          <Picker
            name="Provider"
            icon={Building2}
            logos
            value={provider}
            options={[["", "All providers"], ...providers]}
            choose={(v) => filter({ provider: v || undefined })}
          />
        )}
        <Picker
          multiple
          name="Capabilities"
          icon={SlidersHorizontal}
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
          <button
            className="icon"
            disabled={!sort}
            aria-label={descending ? "Sort ascending" : "Sort descending"}
            onClick={() => filter({ descending: !descending })}
          >
            {descending ? <ArrowDown size={15} /> : <ArrowUp size={15} />}
          </button>
        </div>
      </fieldset>
      <div className="resultline">
        <span role="status" aria-label={loading ? "Loading models" : undefined}>
          {showSkeleton ? (
            <span className="placeholder" />
          ) : (
            <>
              {count.toLocaleString("en-US")} {count === 1 ? "model" : "models"}
            </>
          )}
        </span>
        <MoreFilters
          expanded={expanded}
          count={advanced}
          toggle={() => setExpanded((v) => !v)}
        />
        {!!(
          search ||
          (!scoped && provider) ||
          required.length > 0 ||
          status ||
          advanced
        ) && <button onClick={reset}>Clear filters</button>}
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
      {!catalog && !loading ? null : !showSkeleton && !models.length ? (
        <div className="notice">No matching models</div>
      ) : (
        <div className="panel">
          <table aria-label="Model offerings" aria-busy={showSkeleton}>
            <thead>
              <tr>
                {columns.map((c) => {
                  const sorted = sort === c;
                  const Icon = sorted
                    ? descending
                      ? ArrowDown
                      : ArrowUp
                    : ArrowUpDown;
                  return (
                    <th
                      key={c}
                      aria-sort={
                        sorted
                          ? descending
                            ? "descending"
                            : "ascending"
                          : undefined
                      }
                    >
                      {scoped && c === "Provider" ? (
                        "Type"
                      ) : c === "Capabilities" ? (
                        c
                      ) : (
                        <button
                          onClick={() =>
                            filter({
                              sort: c,
                              descending: (sorted && !descending) || undefined,
                            })
                          }
                        >
                          {c}
                          <Icon size={13} />
                        </button>
                      )}
                    </th>
                  );
                })}
                <th aria-label="Compare" />
              </tr>
            </thead>
            <tbody>
              {showSkeleton
                ? Array.from({ length: size }, (_, i) => (
                    <tr className="row-loader" key={i} aria-hidden>
                      {columns.map((column) => (
                        <td key={column}>
                          {column === "Provider" ? (
                            <div className="line">
                              <span className="placeholder symbol" />
                              <span className="placeholder" />
                            </div>
                          ) : column === "Capabilities" ? (
                            <div className="tags">
                              <span className="placeholder" />
                              <span className="placeholder" />
                            </div>
                          ) : (
                            <>
                              <span className="placeholder" />
                              {column === "Model" && (
                                <span className="placeholder" />
                              )}
                            </>
                          )}
                        </td>
                      ))}
                      <td />
                    </tr>
                  ))
                : models.map((m) => (
                    <tr
                      key={key(m)}
                      onClick={(e) => {
                        e.currentTarget
                          .querySelector("button")
                          ?.focus({ preventScroll: true });
                        setSelected(key(m));
                      }}
                    >
                      <td>
                        <button className="model">{m.name}</button>
                        <a
                          className="model-link"
                          href={modelPath(m)}
                          onClick={(e) => e.stopPropagation()}
                        >
                          <code title={m.upstream_id}>{m.upstream_id}</code>
                        </a>
                      </td>
                      <td>
                        {scoped ? (
                          m.model_type ? (
                            label(m.model_type)
                          ) : (
                            "—"
                          )
                        ) : (
                          <div className="line">
                            <ProviderIcon id={m.provider} />
                            <span title={m.provider_name}>
                              {m.provider_name}
                            </span>
                          </div>
                        )}
                      </td>
                      <td
                        data-label={
                          m.access === "oauth_plan" ? undefined : "In"
                        }
                      >
                        <RateCell model={m} direction="input" />
                      </td>
                      <td
                        data-label={
                          m.access === "oauth_plan" ? undefined : "Out"
                        }
                      >
                        <RateCell model={m} direction="output" />
                      </td>
                      <td
                        data-label="Ctx"
                        title={m.context?.toLocaleString("en-US")}
                      >
                        {tokens(m.context)}
                      </td>
                      <td>
                        <div className="tags">
                          {Object.entries(capabilities)
                            .filter(([k]) => m.capabilities?.[k])
                            .slice(0, 3)
                            .map(([k, title]) => (
                              <span key={k} className={k}>
                                {title}
                              </span>
                            ))}
                        </div>
                      </td>
                      <td>
                        <span className={"badge " + m.status}>
                          {label(m.status)}
                        </span>
                      </td>
                      <td>
                        <CompareButton
                          model={m}
                          selection={selection}
                          setSelection={setSelection}
                        />
                      </td>
                    </tr>
                  ))}
            </tbody>
          </table>
          {!showSkeleton && (count > size || offset > 0) && (
            <div className="pager">
              {offset + 1}–{offset + models.length} of{" "}
              {count.toLocaleString("en-US")}
              <button
                className="icon"
                aria-label="Previous page"
                disabled={!offset}
                onClick={() =>
                  change({
                    ...filters,
                    offset: offset > size ? offset - size : undefined,
                  })
                }
              >
                <ChevronLeft size={16} />
              </button>
              <button
                className="icon"
                aria-label="Next page"
                disabled={offset + size >= count}
                onClick={() => change({ ...filters, offset: offset + size })}
              >
                <ChevronRight size={16} />
              </button>
            </div>
          )}
        </div>
      )}
      <Comparison selection={selection} setSelection={setSelection} />
      {model && catalog && (
        <Details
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
