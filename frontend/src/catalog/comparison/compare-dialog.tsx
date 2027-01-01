import "../details/article.css";
import { nextPriceCheck } from "../pricing/expiry";
import { CostCalculator } from "../pricing/calculator";
import { Skeleton } from "../../ui/atoms/skeleton";
import { IconButton } from "../../ui/molecules/icon-button";
import { CatalogRetry } from "../catalog-retry";
import { Dialog } from "../../ui/organisms/dialog";
import { StatusBadge } from "../status-badge";
import { RateCell } from "../pricing/rate-cell";
import type { ReactNode } from "react";
import { X } from "lucide-react";
import { type Offering, useCompareModels } from "../../api/catalog";
import { key, label, modelPath, price, supportedNames } from "../format";
import { ProviderIcon } from "../providers/provider-icon";
const rows: [string, (m: Offering) => ReactNode][] = [
  ["Type", (m) => m.model_type && label(m.model_type)],
  ["Status", (m) => <StatusBadge status={m.status} />],
  ["Input price", (m) => <RateCell model={m} direction="input" />],
  ["Output price", (m) => <RateCell model={m} direction="output" />],
  [
    "Cache read",
    (m) => (m.prices?.cache_read != null ? price(m.prices.cache_read) : null),
  ],
  ["Context", (m) => m.context?.toLocaleString("en-US")],
  ["Max output", (m) => m.output_limit?.toLocaleString("en-US")],
  ["Input formats", (m) => m.inputs?.join(", ")],
  ["Output formats", (m) => m.outputs?.join(", ")],
  ["Capabilities", (m) => supportedNames(m.capabilities).map(label).join(", ")],
  ["Parameters", (m) => supportedNames(m.parameters).join(", ")],
  ["Recommended API", (m) => m.details?.recommended_api],
  ["Retirement", (m) => m.retirement],
  ["Replacements", (m) => m.replacements?.join(", ")],
];

export function CompareDialog({
  selection,
  close,
}: {
  selection: Offering[];
  close: () => void;
}) {
  const { data, isError, error, refetch } = useCompareModels(
    {
      ids: selection.map(key),
    },
    {
      query: {
        refetchInterval: ({ state }) => nextPriceCheck(state.data?.models),
      },
    },
  );
  const models = data?.models ?? selection;
  return (
    <Dialog titleId="compare-title" className="comparison" onClose={close}>
      <div className="detail-head">
        <div className="identity">
          <h2 id="compare-title" tabIndex={-1}>
            Compare models
          </h2>
          <span>Base prices in USD per 1M tokens</span>
        </div>
        <IconButton
          label="Close comparison"
          onClick={close}
          icon={X}
          size={19}
        />
      </div>
      {isError && (
        <CatalogRetry error={error} inline retry={() => void refetch()}>
          Could not load comparison.
        </CatalogRetry>
      )}
      {data?.sources.some((source) => source.stale) && (
        <p role="status" className="warning">
          Some prices or capabilities may be outdated.
        </p>
      )}
      <div
        className="compare-grid"
        role="region"
        aria-label="Model differences"
      >
        <table aria-label="Comparison" aria-busy={!data && !isError}>
          <thead>
            <tr>
              <th scope="col">Model</th>
              {models.map((m) => (
                <th scope="col" key={key(m)}>
                  <div>
                    <ProviderIcon
                      id={m.provider}
                      iconKey={m.provider_icon_key}
                    />
                    {m.provider_name}
                  </div>
                  <a href={modelPath(m)}>{m.name}</a>
                  <code>{m.upstream_id}</code>
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map(([name, read]) => {
              const cells = models.map(read);
              if (!cells.some(Boolean)) return null;
              return (
                <tr key={name}>
                  <th scope="row">{name}</th>
                  {models.map((m, i) => (
                    <td key={key(m)}>{cells[i] || "—"}</td>
                  ))}
                </tr>
              );
            })}
            {!data && !isError && (
              <tr inert>
                <th>
                  <Skeleton />
                </th>
                {selection.map((m) => (
                  <td key={key(m)}>
                    <Skeleton />
                  </td>
                ))}
              </tr>
            )}
          </tbody>
        </table>
      </div>
      {data && <CostCalculator models={data.models} />}
    </Dialog>
  );
}
