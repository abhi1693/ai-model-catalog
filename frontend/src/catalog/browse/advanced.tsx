import { Button } from "../../ui/atoms/button";
import { Check, ListFilter, X } from "lucide-react";
import type { BrowseCatalogParams, BrowsePage } from "../../api/catalog";
import { label } from "../format";
import { Picker } from "../../ui/molecules/picker";

const fields = [
  ["type", "Model type", "types"],
  ["input", "Input modality", "inputs"],
  ["output", "Output modality", "outputs"],
  ["parameter", "Supported parameters", "parameters"],
] as const;
const booleans = [
  ["open_weights", "Open weights"],
  ["priced", "With pricing"],
] as const;
const limits = [
  "8,192",
  "32,768",
  "65,536",
  "128,000",
  "200,000",
  "500,000",
  "1,000,000",
];
const options = (items: string[] = [], raw = false) =>
  items.map((key): [string, string] => [key, raw ? key : label(key)]);

type FilterProps = {
  facets?: BrowsePage;
  filters: BrowseCatalogParams;
  scoped: boolean;
  filter: (patch: BrowseCatalogParams) => void;
};
export function activeFilters(filters: BrowseCatalogParams) {
  return (
    fields.reduce((count, [key]) => count + (filters[key]?.length ?? 0), 0) +
    [
      filters.min_context,
      filters.protocol,
      filters.open_weights != null,
      filters.priced != null,
      filters.include?.length,
    ].filter(Boolean).length
  );
}

export function MoreFilters({
  expanded,
  count,
  toggle,
}: {
  expanded: boolean;
  count: number;
  toggle: () => void;
}) {
  return (
    <Button
      className="more-filters"
      aria-label="More filters"
      aria-expanded={expanded}
      aria-controls="advanced"
      onClick={toggle}
    >
      <ListFilter size={15} />
      <span>Filters</span>
      {count > 0 && <strong>{count}</strong>}
    </Button>
  );
}

export function AdvancedFilters({
  filters,
  filter,
  facets,
  scoped,
}: FilterProps) {
  const plans = facets?.available_plans ?? [];
  const subscribed = !!filters.include?.length;
  const minimum = filters.min_context?.toLocaleString("en-US") ?? "";
  return (
    <div className="extra-filters" role="group" aria-label="Advanced filters">
      {fields.map(([key, name, source]) => (
        <Picker
          key={key}
          multiple
          name={name}
          caption={key === "parameter" ? "Parameters" : name}
          value={filters[key] ?? []}
          options={options(facets?.[source], key === "parameter")}
          choose={(v) => filter({ [key]: v.length ? v : undefined })}
        />
      ))}
      <Picker
        name="API protocol"
        options={[["", "All protocols"], ...options(facets?.protocols, true)]}
        value={filters.protocol ?? ""}
        choose={(v) => filter({ protocol: v || undefined })}
      />
      <Picker
        name="Minimum context"
        options={[
          ["", "Min. context"],
          ...limits.map((n): [string, string] => [n, n + "+ tokens"]),
        ]}
        value={minimum}
        choose={(v) =>
          filter({ min_context: v ? Number(v.replaceAll(",", "")) : undefined })
        }
      />
      <div className="toggle-filters">
        {booleans.map(([key, name]) => (
          <Button
            key={key}
            aria-pressed={!!filters[key]}
            onClick={() => filter({ [key]: filters[key] ? undefined : true })}
          >
            <Check size={14} />
            {name}
          </Button>
        ))}
        {!scoped && plans.length > 0 && (
          <Button
            aria-pressed={subscribed}
            onClick={() =>
              filter({
                include: subscribed ? undefined : plans,
                provider:
                  subscribed && plans.includes(filters.provider ?? "")
                    ? undefined
                    : filters.provider,
              })
            }
          >
            <Check size={14} />
            Include subscription plans
          </Button>
        )}
      </div>
    </div>
  );
}

export function ActiveFilters({
  filters,
  filter,
}: Pick<FilterProps, "filters" | "filter">) {
  const chips = [
    ...(filters.capability ?? []).map((v) => ({
      name: label(v),
      remove: () =>
        filter({
          capability:
            filters.capability?.length === 1
              ? undefined
              : filters.capability?.filter((other) => other !== v),
        }),
    })),
    ...fields.flatMap(([key, name]) =>
      (filters[key] ?? []).map((v) => ({
        name:
          key === "parameter"
            ? v
            : (key === "input" || key === "output"
                ? name.split(" ")[0] + " · "
                : "") + label(v),
        remove: () =>
          filter({
            [key]:
              filters[key]?.length === 1
                ? undefined
                : filters[key]?.filter((other) => other !== v),
          }),
      })),
    ),
    ...booleans.flatMap(([key, name]) =>
      filters[key] != null
        ? [
            {
              name: filters[key]
                ? name
                : "Without " + (key === "priced" ? "pricing" : "open weights"),
              remove: () => filter({ [key]: undefined }),
            },
          ]
        : [],
    ),
    ...(filters.protocol
      ? [
          {
            name: filters.protocol,
            remove: () => filter({ protocol: undefined }),
          },
        ]
      : []),
    ...(filters.min_context
      ? [
          {
            name: filters.min_context.toLocaleString("en-US") + "+ tokens",
            remove: () => filter({ min_context: undefined }),
          },
        ]
      : []),
    ...(filters.include?.length
      ? [
          {
            name: "Subscription plans",
            remove: () =>
              filter({
                include: undefined,
                provider: filters.include?.includes(filters.provider ?? "")
                  ? undefined
                  : filters.provider,
              }),
          },
        ]
      : []),
  ];
  return chips.length ? (
    <div className="applied">
      {chips.map(({ name, remove }) => (
        <Button key={name} aria-label={"Remove " + name} onClick={remove}>
          {name}
          <X size={13} />
        </Button>
      ))}
    </div>
  ) : null;
}
