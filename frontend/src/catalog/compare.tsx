import { RateCell } from "./rate-cell";
import { useModal } from "./use-modal";
import { useState, type ReactNode } from "react";
import { Check, Columns2, Plus, X } from "lucide-react";
import { useCompareModels, type Offering } from "../api/catalog";
import { key, label, modelPath, price } from "./format";
import { ProviderIcon } from "./provider-icon";

type SelectionProps = {
  selection: Offering[];
  setSelection: (next: Offering[]) => void;
};

export function CompareButton({
  model,
  selection,
  setSelection,
}: SelectionProps & { model: Offering }) {
  const chosen = selection.some((m) => key(m) === key(model));
  const action = chosen ? "Remove from comparison" : "Add to comparison";
  const full = !chosen && selection.length >= 5;
  return (
    <button
      className="compare-button"
      title={full ? "Choose up to five models" : action}
      aria-label={action}
      aria-pressed={chosen}
      disabled={full}
      onClick={(event) => {
        event.stopPropagation();
        setSelection(
          chosen
            ? selection.filter((m) => key(m) !== key(model))
            : [...selection, model],
        );
      }}
    >
      {chosen ? <Check size={16} /> : <Plus size={16} />}
    </button>
  );
}

const rows: [string, (m: Offering) => ReactNode][] = [
  ["Type", (m) => m.model_type && label(m.model_type)],
  [
    "Status",
    (m) => <span className={"badge " + m.status}>{label(m.status)}</span>,
  ],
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
  [
    "Capabilities",
    (m) =>
      Object.entries(m.capabilities ?? {})
        .filter(([, value]) => value)
        .map(([id]) => label(id))
        .sort()
        .join(", "),
  ],
  [
    "Parameters",
    (m) =>
      Object.entries(m.parameters ?? {})
        .filter(([, value]) => value)
        .map(([id]) => id)
        .sort()
        .join(", "),
  ],
  ["Recommended API", (m) => m.details?.recommended_api],
  ["Retirement", (m) => m.retirement],
  ["Replacements", (m) => m.replacements?.join(", ")],
];

function CompareDialog({
  selection,
  close,
}: {
  selection: Offering[];
  close: () => void;
}) {
  const dialog = useModal();
  const { data, isError, refetch } = useCompareModels({
    ids: selection.map(key),
  });
  const models = data?.models ?? selection;
  return (
    <dialog
      className="comparison"
      ref={dialog}
      aria-labelledby="compare-title"
      onCancel={close}
      onClick={(event) => {
        if (event.target === event.currentTarget) close();
      }}
    >
      <div className="detail-head">
        <div className="identity">
          <h2 id="compare-title">Compare models</h2>
          <span>Base prices in USD per 1M tokens</span>
        </div>
        <button className="icon" aria-label="Close comparison" onClick={close}>
          <X size={19} />
        </button>
      </div>
      {isError && (
        <div role="alert" className="rate-error">
          Could not load comparison.{" "}
          <button onClick={() => void refetch()}>Retry</button>
        </div>
      )}
      {data?.sources.some((source) => source.stale) && (
        <p role="status" className="warning">
          Some prices or capabilities may be outdated.
        </p>
      )}
      <div
        className="compare-grid"
        tabIndex={0}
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
                    <ProviderIcon id={m.provider} />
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
              <tr aria-hidden>
                <th>
                  <span className="placeholder" />
                </th>
                {selection.map((m) => (
                  <td key={key(m)}>
                    <span className="placeholder" />
                  </td>
                ))}
              </tr>
            )}
          </tbody>
        </table>
      </div>
    </dialog>
  );
}

export function Comparison({ selection, setSelection }: SelectionProps) {
  const [open, setOpen] = useState(false);
  if (!selection.length) return null;
  return (
    <>
      <div role="group" aria-label="Selected models" className="compare-bar">
        <div className="selected-models">
          {selection.map((m) => (
            <button
              key={key(m)}
              title={m.provider_name + " · " + m.name}
              aria-label={"Remove " + m.name + " from comparison"}
              onClick={() =>
                setSelection(selection.filter((other) => key(other) !== key(m)))
              }
            >
              <ProviderIcon id={m.provider} />
              <span>{m.name}</span>
              <X size={12} />
            </button>
          ))}
        </div>
        <button
          className="compare-action"
          disabled={selection.length < 2}
          onClick={() => setOpen(true)}
        >
          <Columns2 size={16} />
          Compare {selection.length}{" "}
          {selection.length === 1 ? "model" : "models"}
        </button>
        <button
          aria-label="Clear comparison"
          className="icon"
          onClick={() => setSelection([])}
        >
          <X size={16} />
        </button>
      </div>
      {open && (
        <CompareDialog selection={selection} close={() => setOpen(false)} />
      )}
    </>
  );
}
