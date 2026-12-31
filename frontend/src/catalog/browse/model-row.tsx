import { Button } from "../../ui/atoms/button";
import { StatusBadge } from "../status-badge";
import { RateCell } from "../pricing/rate-cell";
import { CompareButton } from "../comparison/compare-button";
import type { SelectionProps } from "../comparison/comparison";
import { ProviderIcon } from "../providers/provider-icon";
import type { Offering } from "../../api/catalog";
import { capabilities, key, label, modelPath, tokens } from "../format";

export function ModelRow({
  model: m,
  scoped,
  select,
  selection,
  setSelection,
}: SelectionProps & {
  model: Offering;
  scoped: boolean;
  select: (id: string) => void;
}) {
  return (
    <tr
      onClick={(e) => {
        e.currentTarget.querySelector("button")?.focus({ preventScroll: true });
        select(key(m));
      }}
    >
      <td>
        <Button className="model">{m.name}</Button>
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
            <ProviderIcon id={m.provider} iconKey={m.provider_icon_key} />
            <span title={m.provider_name}>{m.provider_name}</span>
          </div>
        )}
      </td>
      <td data-label={m.access === "oauth_plan" ? undefined : "In"}>
        <RateCell model={m} direction="input" />
      </td>
      <td data-label={m.access === "oauth_plan" ? undefined : "Out"}>
        <RateCell model={m} direction="output" />
      </td>
      <td data-label="Ctx" title={m.context?.toLocaleString("en-US")}>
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
        <StatusBadge status={m.status} />
      </td>
      <td>
        <CompareButton
          model={m}
          selection={selection}
          setSelection={setSelection}
        />
      </td>
    </tr>
  );
}
